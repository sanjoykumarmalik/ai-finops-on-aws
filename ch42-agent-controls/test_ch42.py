import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import agent_controls as ac
import budget_guard as bg
import sqltest

HERE = pathlib.Path(__file__).resolve().parent


def test_task_cost_and_pruning():
    p = ac.prices()
    assert ac.task_cost(p, 9) == pytest.approx(sum(ac.aa.task(p, 9).values()), rel=1e-9)   # same as Chapter 41
    assert ac.task_cost(p, 40, prune=True) < 0.4 * ac.task_cost(p, 40)
    assert ac.task_cost(p, 5, prune=True) == pytest.approx(ac.task_cost(p, 5))             # nothing pruned yet
    g_tools = ac.task_cost(p, 12, guard="tool_results") - ac.task_cost(p, 12)
    g_full = ac.task_cost(p, 12, guard="full_prompt") - ac.task_cost(p, 12)
    assert g_tools == pytest.approx(11 * 3 * 0.00008) and g_full > 10 * g_tools


def test_calibration_matches_chapter_41_at_40_turns():
    p = ac.prices()
    for name, run in ac.agent_runs().items():
        r = ac.evaluate(p, run, ac.LOOP_SHARE[name], 40)
        assert r["resolved"] == pytest.approx(run["resolve"]) and r["wrong"] == pytest.approx(run["wrong"])


def test_caps_and_controls():
    p = ac.prices()
    chosen = {}
    for name, run in ac.agent_runs().items():
        best, _ = ac.best_cap(p, run, ac.LOOP_SHARE[name], detect=True, prune=True)
        chosen[name] = best["cap"]
    assert chosen == {"duplicate": 12, "price_variance": 20, "missing_po": 40, "tax_coding": 30, "other": 40}
    s0, t0 = ac.monthly(p, {k: {"cap": 40} for k in chosen})
    s1, t1 = ac.monthly(p, {k: {"cap": c, "detect": True, "prune": True} for k, c in chosen.items()})
    assert s1 < 0.5 * s0 and t1 < t0


def test_max_spend_bound():
    p = ac.prices()
    assert ac.max_spend(p, 40) == pytest.approx(0.852, abs=0.001)
    assert ac.max_spend(p, 40, prune=False) > 2.5 * ac.max_spend(p, 40)
    for n in (6, 12, 40):        # the bound covers the expected-case cost of any task within the cap
        assert ac.max_spend(p, n) > ac.task_cost(p, n, prune=True)


def test_budget_guard_stubbed_loop():
    brt = boto3.client("bedrock-runtime", region_name="us-east-1")
    tu = {"toolUse": {"toolUseId": "t1", "name": "erp_search_receipts", "input": {"po": "PO-77"}}}
    usage = {"inputTokens": 1200, "outputTokens": 250, "totalTokens": 6050, "cacheReadInputTokens": 4600}
    calls = []
    with Stubber(brt) as s:
        for _ in range(3):
            s.add_response("converse", {"output": {"message": {"role": "assistant", "content": [tu]}},
                                        "stopReason": "tool_use", "metrics": {"latencyMs": 900}, "usage": usage},
                           {"modelId": bg.MODEL, "system": ANY, "messages": ANY, "toolConfig": ANY,
                            "inferenceConfig": {"maxTokens": 512}, "requestMetadata": ANY})
        r = bg.run_task(brt, {"exception_id": "E-9"}, [{"toolSpec": {"name": "erp_search_receipts",
                        "inputSchema": {"json": {"type": "object"}}}}],
                        lambda n, a: calls.append(n) or "no receipt found", bg.TaskBudget(0.85, 40))
    assert r["status"] == "escalated" and r["reason"].startswith("loop") and r["turns"] == 3 and len(calls) == 2
    b = bg.TaskBudget(0.01, 40)
    assert b.record_model({"inputTokens": 10000, "outputTokens": 0}).startswith("budget")


def test_rate_limit_and_query_42_1():
    ctl = boto3.client("bedrock-agentcore-control", region_name="us-east-1")
    with Stubber(ctl) as s:
        s.add_response("create_gateway_rate_limit", {
            "rateLimitId": "companyasaasprod-tool-backstop", "gatewayIdentifier": "companyasaasprod-erp-tools-abcdefghij",
            "dimensionKeys": ["toolName"], "entries": [{"dimensions": {"toolName": "erp_search_receipts"}}],
            "status": "ACTIVE", "createdAt": "2026-12-10T00:00:00Z", "updatedAt": "2026-12-10T00:00:00Z"},
            {"gatewayIdentifier": "companyasaasprod-erp-tools-abcdefghij", "rateLimitId": "companyasaasprod-tool-backstop",
             "description": ANY, "dimensionKeys": ["toolName"],
             "entries": [{"dimensions": {"toolName": "erp_search_receipts"},
                          "requests": [{"rate": 600.0, "period": "minute"}]}]})
        assert bg.create_tool_rate_limit(ctl, "companyasaasprod-erp-tools-abcdefghij",
                                         {"erp_search_receipts": 600})["status"] == "ACTIVE"
    con = sqltest.companyasaasprod_db(scale=0.002)
    rows = []
    for t in range(1, 5):        # a normal 4-turn task
        rows.append(("s-a", "missing_po", t, 1000 + 850 * t, 250, 4600, f"tool{t}", f"h{t}"))
    for t in range(1, 21):       # a looper: same call over and over
        rows.append(("s-b", "missing_po", t, 1000 + 850 * t, 250, 4600, "erp_search_receipts", "same"))
    vals = ",".join(f"('{a}','{b}',{c},{d},{e},{f},'{g}','{h}', DATE '2026-11-15')" for a, b, c, d, e, f, g, h in rows)
    con.execute(f"""CREATE TABLE calls AS SELECT * FROM (VALUES {vals}) AS v(session_id, category, turn, input_tokens,
                    output_tokens, cache_read_tokens, tool_name, tool_args_hash, day)""")
    df = sqltest.run(con, HERE / "sql/42-01-runaway-tasks.sql", calls_table="calls", in_price="0.0000011",
                     out_price="0.0000055", cache_read_price="0.00000011", budget_usd="0.2", start_day="2026-11-01",
                     end_day="2026-11-30").set_index("category")
    r = df.loc["missing_po"]
    assert r["tasks"] == 2 and r["max_turns"] == 20 and r["tasks_over_budget"] == 1
    assert r["share_usd_looping"] > 0.9
