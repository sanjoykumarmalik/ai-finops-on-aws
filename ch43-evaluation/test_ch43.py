import pathlib
import random

import boto3
import pytest
from botocore.stub import ANY, Stubber

import evaluation_economics as ee
import judge
import sqltest

HERE = pathlib.Path(__file__).resolve().parent


def test_prices_and_formulas():
    p = ee.prices()
    assert p["Claude Haiku 5.5"][0] * 1e6 == pytest.approx(0.11) and p["Claude Sonnet 5.5"][1] * 1e6 == pytest.approx(11.0)
    assert p["agentcore_list"][0] * 1e6 == pytest.approx(2.40) and p["agentcore_list"][1] * 1e6 == pytest.approx(12.0)
    assert ee.n_ci(0.86, 0.01) == 4626
    assert ee.n_two_arms(0.87, 0.02) == 3722
    assert ee.inflation(0.95, 0.80) == pytest.approx(1 / 0.75 ** 2)
    assert ee.corrected(0.95 * 0.86 + 0.20 * 0.14, 0.95, 0.80) == pytest.approx(0.86)


def test_assistant_plan_people_dominate():
    rows = ee.assistant_plan(ee.prices())
    human = rows["human only (2 min per answer)"]["usd"]
    cheap = rows["judge Claude Haiku 5.5"]
    allt = rows["judge Claude Haiku 5.5, all traffic"]
    assert human > 30 * cheap["usd"]
    assert cheap["fixed"] > 0.9 * cheap["usd"]                 # calibration labels are most of the cost
    assert allt["usd"] - cheap["usd"] < 100                     # judging everything costs < USD 100 more
    _, n = ee.stratified(1000, ee.STRATA, 200)
    assert n == 260 + 540 + 200 + 200


def test_canary_and_agent_plan():
    p = ee.prices()
    c = ee.canary(p)
    assert c["Claude Sonnet 5.5"]["days"] < c["Claude Haiku 5.5"]["days"]
    rows, info = ee.agent_plan(p)
    assert info["list"] / info["page"] > 10
    assert rows["human audit only"]["usd"] > 20 * rows["AgentCore Evaluations, pricing page rates"]["usd"]
    assert min(r["usd"] for r in rows.values()) < 0.05 * ee.AGENT["loss_per_point"]


def test_calibrate_and_estimate_recover_truth():
    rng = random.Random(43)
    se, sp, truth = 0.95, 0.80, 0.86
    labels = [rng.random() < truth for _ in range(20_000)]
    verdicts = [(rng.random() < se) if h else (rng.random() > sp) for h in labels]
    se_hat, sp_hat = judge.calibrate(list(zip(labels[:4000], verdicts[:4000])))
    assert se_hat == pytest.approx(se, abs=0.02) and sp_hat == pytest.approx(sp, abs=0.04)
    e = judge.estimate(verdicts[4000:], se, sp)
    assert e["low"] < truth < e["high"] and e["judge_rate"] < truth          # this judge fails good answers more often than it passes bad ones


def test_judge_and_online_eval_stubbed():
    brt = boto3.client("bedrock-runtime", region_name="us-east-1")
    ctl = boto3.client("bedrock-agentcore-control", region_name="us-east-1")
    with Stubber(brt) as s:
        s.add_response("converse", {"output": {"message": {"role": "assistant", "content": [{"text": "PASS"}]}},
                                    "stopReason": "end_turn", "metrics": {"latencyMs": 300},
                                    "usage": {"inputTokens": 2988, "outputTokens": 2, "totalTokens": 2990}},
                       {"modelId": judge.JUDGE_MODEL, "system": ANY, "messages": ANY,
                        "inferenceConfig": {"maxTokens": 5, "temperature": 0}, "requestMetadata": ANY})
        ok, usage = judge.judge_answer(brt, "Approval limit?", "Limit is 5,000.", "5,000")
    assert ok and usage["inputTokens"] == 2988
    with Stubber(ctl) as s:
        s.add_response("create_online_evaluation_config", {
            "onlineEvaluationConfigArn": "arn:aws:bedrock-agentcore:us-east-1:111122223333:online-evaluation-config/x1",
            "onlineEvaluationConfigId": "companyasaasprod_exception_agent_eval-abcdefghij", "createdAt": "2026-12-10T00:00:00Z",
            "status": "ACTIVE", "executionStatus": "ENABLED"},
            {"onlineEvaluationConfigName": "companyasaasprod_exception_agent_eval", "description": ANY,
             "rule": {"samplingConfig": {"samplingPercentage": 40.0}, "sessionConfig": {"sessionTimeoutMinutes": 15}},
             "dataSourceConfig": ANY, "evaluators": [{"evaluatorId": "Builtin.GoalSuccessRate"},
                                                     {"evaluatorId": "Builtin.Correctness"}],
             "outputConfig": ANY, "evaluationExecutionRoleArn": ANY, "enableOnCreate": True, "tags": ANY})
        r = judge.create_online_eval(ctl, "arn:aws:iam::111122223333:role/companyasaasprod-evaluation-role",
                                     "/companyasaasprod/exception-agent", "companyasaasprod_exception_agent", 40)
    assert r["status"] == "ACTIVE"


def test_query_43_1_cost_per_item():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""CREATE TABLE c43 AS SELECT * FROM (VALUES
      ('2026-11','AmazonBedrockAgentCore','Usage','USE1-Evaluations:Consumption-based:BuiltIn-Input:Tier1', 202.4, 84.3, MAP {'resourceTags/feature': 'evaluation'}),
      ('2026-11','AmazonBedrockAgentCore','Usage','USE1-Evaluations:Consumption-based:BuiltIn-Output:Tier1', 34.7, 2.9, MAP {'resourceTags/feature': 'evaluation'}),
      ('2026-11','AmazonBedrockFoundationModels','Usage','USE1-MP:USE1_input_tokens_standard-Units', 59.4, 540.0, MAP {'iamPrincipal/feature': 'evaluation'}),
      ('2026-11','AmazonBedrockFoundationModels','Usage','USE1-MP:USE1_output_tokens_standard-Units', 14.9, 27.0, MAP {'iamPrincipal/feature': 'evaluation'}),
      ('2026-11','AmazonBedrockFoundationModels','Usage','USE1-MP:USE1_input_tokens_standard-Units', 999.0, 1.0, MAP {'iamPrincipal/feature': 'assistant'}))
      AS v(billing_period, line_item_product_code, line_item_line_item_type, line_item_usage_type,
           line_item_unblended_cost, line_item_usage_amount, tags)""")
    con.execute("""CREATE TABLE r43 AS
      SELECT 'agentcore_evaluations' AS method, '2026-11' AS billing_period FROM range(3000)
      UNION ALL SELECT 'judge_model', '2026-11' FROM range(180000)""")
    df = sqltest.run(con, HERE / "sql/43-01-evaluation-spend.sql", cur_table="c43",
                     results_table="r43").set_index("method")
    assert df.loc["agentcore_evaluations", "usd_per_item"] == pytest.approx(237.1 / 3000, abs=1e-5)
    assert df.loc["judge_model", "usd_per_item"] == pytest.approx(74.3 / 180000, abs=1e-5)
    assert df["cost_usd"].sum() == pytest.approx(311.4)
