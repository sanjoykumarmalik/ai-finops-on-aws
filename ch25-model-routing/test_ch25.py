import json
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import route_invoice as ri
import routing_cpso as rc
import sqltest
from tiered_prices import BATCH4, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH4)
CFG = rc.load()


def test_segments_blend_to_post_ch17_averages():
    w = {s: v["share"] for s, v in CFG["segments"].items()}
    q = CFG["models"]["claude-haiku-4-5"]["quality"]
    assert sum(w[s] * q[s]["first_pass"] for s in w) == pytest.approx(0.9805, abs=0.001)
    assert sum(w[s] * q[s]["escape_rate"] for s in w) == pytest.approx(0.00245, abs=0.0001)
    a = rc.evaluate(CFG, T, rc.POLICIES["A all Haiku 4.5 (baseline)"])
    assert a["review_rate"] * CFG["invoices_per_month"] == pytest.approx(11_700, rel=0.02)


def test_attempt_cost_by_hand():
    h = 4610 * 1.10e-6 + 800 * 5.50e-6
    assert rc.attempt_cost(CFG, T, "claude-haiku-4-5") == pytest.approx(h)
    h55 = 4610 * 1.3 * 0.11e-6 + (800 * 1.3 + 400) * 0.55e-6
    assert rc.attempt_cost(CFG, T, "claude-haiku-5-5") == pytest.approx(h55)


def test_policy_ranking_and_formulas():
    r = {k[0]: rc.evaluate(CFG, T, p) for k, p in rc.POLICIES.items()}
    assert r["B"]["cpso"] > r["A"]["cpso"]                 # cheaper tokens, dearer outcomes
    assert r["C"]["cpso"] < r["A"]["cpso"] and r["D"]["cpso"] < r["C"]["cpso"]
    assert r["E"]["model_monthly"] > 3 * r["A"]["model_monthly"]
    tol = rc.escape_tolerance(CFG, T, "claude-haiku-5-5")
    assert tol["max_escape_increase"] == pytest.approx(tol["saving_per_attempt"] / 30)
    ipr = rc.assistant_router(T)
    assert ipr["fee"] == pytest.approx(0.001)
    assert ipr["breakeven_share_from_pro"] == pytest.approx(0.001 / (ipr["nova_pro"] - ipr["nova_lite"]))


def _resp(text, i=4610, o=800):
    return {"output": {"message": {"role": "assistant", "content": [{"text": text}]}}, "stopReason": "end_turn",
            "usage": {"inputTokens": i, "outputTokens": o, "totalTokens": i + o}, "metrics": {"latencyMs": 900}}


def test_router_escalates_once_with_metadata():
    br = boto3.client("bedrock-runtime", region_name="us-east-1")
    good = json.dumps({"supplier": "s", "invoice_number": "1", "total": 10})
    with Stubber(br) as st:
        st.add_response("converse", _resp('{"supplier": "s"}'),
                        {"modelId": ri.model_id("claude-haiku-4-5"), "system": ANY, "messages": ANY,
                         "inferenceConfig": ANY, "requestMetadata": ANY})
        st.add_response("converse", _resp(good),
                        {"modelId": ri.model_id("claude-sonnet-5-5"), "system": ANY, "messages": ANY,
                         "inferenceConfig": ANY, "requestMetadata": ANY})
        r = ri.extract(br, "INVOICE", tenant="t-companyb", trace_id="t1", seen_count=50, pages=2)
        st.assert_no_pending_responses()
    assert r["segment"] == "known" and r["status"] == "validated" and len(r["attempts"]) == 2
    assert r["attempts"][0]["errors"] == ["missing invoice_number", "missing total"]
    assert ri.segment(50, False, 1) == "novel" and ri.segment(19, True, 1) == "novel" and ri.segment(20, True, 4) == "novel"


def test_query_25_1_prices_routes():
    import duckdb
    con = duckdb.connect()
    con.execute("CREATE TABLE cost_ledger (trace_id VARCHAR, model_key VARCHAR, cell_time TIMESTAMP, "
                "ledger_cost DOUBLE, feature VARCHAR, tenant_id VARCHAR)")
    con.execute("CREATE TABLE outcomes (trace_id VARCHAR, status VARCHAR)")
    rows, outs = [], []
    for i in range(100):
        tid = f"k{i}"
        rows.append((tid, "haiku", "2026-11-02 10:00:00", 0.01, "extraction", "t-companyb"))
        if i < 10:                                         # 10 escalations, 3 still need a person
            rows.append((tid, "sonnet", "2026-11-02 10:00:05", 0.02, "extraction", "t-companyb"))
        outs.append((tid, "HumanReviewed" if i < 3 else "Succeeded"))
    con.executemany("INSERT INTO cost_ledger VALUES (?, ?, CAST(? AS TIMESTAMP), ?, ?, ?)", rows)
    con.executemany("INSERT INTO outcomes VALUES (?, ?)", outs)
    df = sqltest.run(con, HERE / "sql/25-01-cpso-by-route.sql", review_cost="3.00").set_index("route")
    assert df.loc["haiku", "traces"] == 90 and df.loc["haiku>sonnet", "traces"] == 10
    assert df.loc["haiku>sonnet", "review_rate"] == pytest.approx(0.3)
    assert df.loc["haiku>sonnet", "cpso_model_plus_review"] == pytest.approx((10 * 0.03 + 3 * 3) / 10)
    assert df.loc["haiku", "cpso_model_plus_review"] == pytest.approx(0.01)
