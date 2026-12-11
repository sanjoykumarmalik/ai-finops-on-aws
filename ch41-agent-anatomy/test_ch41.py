import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import agent_anatomy as aa
import agent_session_cost as asc
import companyasaasprod_agent as la
import sqltest

HERE = pathlib.Path(__file__).resolve().parent
RT = "arn:aws:bedrock-agentcore:us-east-1:111122223333:runtime/companyasaasprod_exception_agent-AbC123"


def test_prices_from_snapshots():
    p = aa.prices()
    assert p["in"] * 1e6 == pytest.approx(1.10) and p["out"] * 1e6 == pytest.approx(5.50)
    assert p["vcpu_h"] == pytest.approx(0.1276) and p["gb_h"] == pytest.approx(0.0169)
    assert p["gateway"] == pytest.approx(0.000005) and p["transition"] == pytest.approx(0.000025)
    assert p["logs_gb"] == pytest.approx(0.50)


def test_turn_cost_by_hand_and_quadratic_growth():
    p = aa.prices()
    t1 = aa.turn(p, 1)
    assert t1["model input"] == pytest.approx(1200 * 1.1e-6)
    assert t1["model output"] == pytest.approx(250 * 5.5e-6)
    t9, t18 = sum(aa.task(p, 9).values()), sum(aa.task(p, 18).values())
    assert t18 > 3 * t9                      # history makes token cost superlinear in turns
    tok = sum(v for k, v in aa.task(p, 9).items() if k.startswith("model"))
    assert tok / t9 > 0.9                    # tokens dominate; runtime is a rounding error


def test_session_stop_and_step_distribution():
    p = aa.prices()
    extra = sum(aa.task(p, 9, stop_session=False).values()) - sum(aa.task(p, 9).values())
    assert extra == pytest.approx((120 * 1.5 + 780 * 0.128) / 3600 * 0.0169)
    s = la.step_samples(11)
    assert abs(sum(s) / len(s) - 11) < 0.3 and max(s) > 30
    c = la.CATEGORIES["missing_po"]
    assert sum(aa.expected_agent(p, c["ag_steps"]).values()) > sum(aa.task(p, c["ag_steps"]).values())


def test_decision_per_category():
    d = aa.decide(aa.prices())
    best = {name: b for name, b, _ in d["rows"]}
    assert best == {"duplicate": "workflow, then agent", "price_variance": "workflow, then agent",
                    "missing_po": "workflow, then agent", "tax_coding": "workflow, then agent",
                    "vendor_master": "human", "other": "agent"}
    assert sum(c["share"] for c in la.CATEGORIES.values()) == pytest.approx(1.0)
    now = aa.today(aa.prices())
    assert 3_240 < now["agent_spend"] < 1.25 * 3_240          # Chapter 5's placeholder was about 15% low
    assert d["total"] < now["total"] and d["automation_spend"] < now["agent_spend"]


def test_lab_stubbed():
    logs = boto3.client("logs", region_name="us-east-1")
    core = boto3.client("bedrock-agentcore", region_name="us-east-1")
    dest = "arn:aws:logs:us-east-1:111122223333:delivery-destination:companyasaasprod-exception-agent-usage-dest"
    with Stubber(logs) as sl, Stubber(core) as sc:
        sl.add_response("put_delivery_source", {"deliverySource": {"name": "companyasaasprod-exception-agent-usage"}},
                        {"name": "companyasaasprod-exception-agent-usage", "resourceArn": RT, "logType": "USAGE_LOGS"})
        sl.add_response("put_delivery_destination", {"deliveryDestination": {"arn": dest}},
                        {"name": "companyasaasprod-exception-agent-usage-dest", "deliveryDestinationConfiguration": ANY})
        sl.add_response("create_delivery", {"delivery": {"id": "d-123"}},
                        {"deliverySourceName": "companyasaasprod-exception-agent-usage", "deliveryDestinationArn": dest})
        sl.add_response("start_query", {"queryId": "q1"}, {"logGroupName": "g", "startTime": 1, "endTime": 2,
                                                           "queryString": asc.USAGE_QUERY})
        sl.add_response("get_query_results", {"status": "Running", "results": []}, {"queryId": "q1"})
        sl.add_response("get_query_results", {"status": "Complete", "results": [[
            {"field": "session_id", "value": "s" * 40}, {"field": "vcpu_h", "value": "0.000925"},
            {"field": "gb_h", "value": "0.01388"}, {"field": "elapsed_s", "value": "33.3"}]]}, {"queryId": "q1"})
        sc.add_response("invoke_agent_runtime", {"contentType": "application/json", "statusCode": 200},
                        {"agentRuntimeArn": RT, "runtimeSessionId": ANY, "payload": ANY})
        sc.add_response("stop_runtime_session", {"runtimeSessionId": "x" * 40, "statusCode": 200},
                        {"agentRuntimeArn": RT, "runtimeSessionId": ANY})
        assert asc.enable_usage_logs(logs, RT, "arn:aws:logs:us-east-1:111122223333:log-group:g") == "d-123"
        sid, status = asc.invoke_and_stop(core, RT, {"exception_id": "E-1001"})
        usage = asc.insights(logs, "g", asc.USAGE_QUERY, 1, 2, sleep=lambda s: None)
    assert sid.startswith("exc-E-1001-") and len(sid) >= 33 and status == 200
    toks = [{"session_id": "s" * 40, "input_tokens": "41400", "output_tokens": "2250",
             "cache_read_tokens": "41400", "turns": "9"}]
    [s] = asc.session_costs(usage, toks)
    assert s["turns"] == 9 and s["cost"]["model input"] == pytest.approx(41400 * 1.1e-6)
    assert s["total"] == pytest.approx(sum(aa.task(aa.prices(), 9)[k] for k in
                                           ("model input", "model output", "model cached prefix")) +
                                       0.000925 * 0.1276 + 0.01388 * 0.0169, rel=0.01)


def test_query_41_1_components():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""CREATE TABLE c41 AS SELECT * FROM (VALUES
      ('2026-11','AmazonBedrockFoundationModels','Usage','USE1-MP:USE1_InputTokenCount-Units', 2400.0, MAP {'iamPrincipal/feature': 'exception-agent'}),
      ('2026-11','AmazonBedrockFoundationModels','Usage','USE1-MP:USE1_OutputTokenCount-Units', 700.0, MAP {'iamPrincipal/feature': 'exception-agent'}),
      ('2026-11','AmazonBedrockFoundationModels','Usage','USE1-MP:USE1_CacheReadInputTokenCount-Units', 250.0, MAP {'iamPrincipal/feature': 'exception-agent'}),
      ('2026-11','AmazonBedrockAgentCore','Usage','USE1-Runtime:Consumption-based:Memory-v2', 40.0, MAP {'resourceTags/feature': 'exception-agent'}),
      ('2026-11','AmazonBedrockAgentCore','Usage','USE1-Runtime:Consumption-based:vCPU-v2', 7.0, MAP {'resourceTags/feature': 'exception-agent'}),
      ('2026-11','AmazonBedrockAgentCore','Usage','USE1-Memory:Consumption-based:Long-Term-Memory-Retrieval', 27.0, MAP {'resourceTags/feature': 'exception-agent'}),
      ('2026-11','AmazonBedrockFoundationModels','Usage','USE1-MP:USE1_InputTokenCount-Units', 999.0, MAP {'iamPrincipal/feature': 'extraction'}))
      AS v(billing_period, line_item_product_code, line_item_line_item_type, line_item_usage_type, line_item_unblended_cost, tags)""")
    con.execute("""CREATE TABLE o41 AS SELECT 'exception_resolved' AS outcome_type, true AS succeeded,
                   '2026-11' AS billing_period FROM range(50000)""")
    df = sqltest.run(con, HERE / "sql/41-01-agent-cost-by-component.sql", cur_table="c41",
                     outcomes_table="o41").set_index("component")
    assert df.loc["model input", "cost_usd"] == pytest.approx(2400)
    assert df.loc["model cached input", "cost_usd"] == pytest.approx(250)
    assert df.loc["runtime memory", "cost_usd"] == pytest.approx(40)
    assert df.loc["memory", "cost_usd"] == pytest.approx(27)
    assert df["cost_usd"].sum() == pytest.approx(3424)
    assert df.loc["model input", "usd_per_1k_resolved"] == pytest.approx(48.0)
