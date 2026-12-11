import json
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import batch_job as bj
import batch_planner as bp
import quota_lookup as ql
import sqltest
from tiered_prices import BATCH4, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH4)


def test_formula_28_1_and_weekend_plan():
    p = bp.prices(T)
    c = bp.per_record(p)
    assert c["batch"] == pytest.approx(c["on_demand"] / 2)
    w = bp.weekend_plan(T)
    assert w["by_fallback"][0.0] == pytest.approx(w["on_demand"] / 2)
    assert w["by_fallback"][1.0] == pytest.approx(w["on_demand"])
    assert w["by_fallback"][0.2] == pytest.approx(w["on_demand"] * 0.6)


def test_split_jobs_respects_quotas():
    assert bp.split_jobs(50, 100, 50_000) == []
    jobs = bp.split_jobs(120_001, 100, 50_000)
    assert sum(jobs) == 120_001 and len(jobs) == 3 and max(jobs) - min(jobs) <= 1


def test_cache_vs_batch_crossover():
    x = bp.crossover_prefix(T, 3610, 800, 0.9, "5m")
    c = bp.cache_vs_batch(T, x, 3610, 800, 0.9, "5m")
    assert c["batch"] == pytest.approx(c["on_demand_cached"])
    small = bp.cache_vs_batch(T, 6200, 3610, 800, 0.9, "5m")
    assert small["batch"] < small["on_demand_cached"]


def test_submit_stop_and_redrive():
    br = boto3.client("bedrock", region_name="us-east-1")
    arn = "arn:aws:bedrock:us-east-1:111122223333:model-invocation-job/abc123"
    with Stubber(br) as st:
        st.add_response("create_model_invocation_job", {"jobArn": arn},
                        {"jobName": "wk-2026-11-28", "roleArn": ANY, "modelId": ANY, "modelInvocationType": "Converse",
                         "clientRequestToken": ANY, "timeoutDurationInHours": 30, "inputDataConfig": ANY,
                         "outputDataConfig": ANY, "tags": ANY})
        st.add_response("get_model_invocation_job", {
            "jobArn": arn, "jobName": "wk", "modelId": "m", "roleArn": "arn:aws:iam::111122223333:role/r",
            "status": "InProgress", "submitTime": "2026-11-28T06:00:00Z",
            "inputDataConfig": {"s3InputDataConfig": {"s3Uri": "s3://b/i/"}},
            "outputDataConfig": {"s3OutputDataConfig": {"s3Uri": "s3://b/o/"}}}, {"jobIdentifier": arn})
        st.add_response("stop_model_invocation_job", {}, {"jobIdentifier": arn})
        got = bj.submit(br, name="wk-2026-11-28", role_arn="arn:aws:iam::111122223333:role/r",
                        model_id="anthropic.claude-haiku-4-5-20251001-v1:0", input_uri="s3://b/i/",
                        output_uri="s3://b/o/", timeout_hours=30)
        out = [json.dumps({"recordId": "t1", "modelInput": {}, "modelOutput": {"output": {}}}),
               json.dumps({"recordId": "t3", "modelInput": {}, "error": {"errorCode": 400, "errorMessage": "bad"}})]
        r = bj.at_fallback(br, got, ["t1", "t2", "t3", "t4"], out)
    assert r["stopped"] and r["redrive_on_demand"] == ["t2", "t3", "t4"] and r["fallback_share"] == 0.75
    with pytest.raises(ValueError):
        bj.submit(br, name="x", role_arn="r", model_id="m", input_uri="s3://b", output_uri="s3://b", timeout_hours=12)
    line = json.loads(bj.write_jsonl([bj.record("t1", "DOC", "SYS")]).strip())
    assert line["recordId"] == "t1" and line["modelInput"]["inferenceConfig"]["maxTokens"] == 1300


def test_quota_lookup_paginates_and_filters():
    sq = boto3.client("service-quotas", region_name="us-east-1")

    def q(name, v):
        return {"ServiceCode": "bedrock", "QuotaName": name, "QuotaCode": "L-" + str(abs(hash(name)) % 10**8),
                "Value": v, "Adjustable": False}
    with Stubber(sq) as st:
        st.add_response("list_service_quotas", {"Quotas": [q("Minimum number of records per batch inference job for Claude Haiku 4.5", 100),
                                                           q("On-demand InvokeModel tokens per minute for Claude Haiku 4.5", 1)],
                                                "NextToken": "n"}, {"ServiceCode": "bedrock", "MaxResults": 100})
        st.add_response("list_service_quotas", {"Quotas": [q("Records per batch inference job for Claude Haiku 4.5", 50000),
                                                           q("Records per batch inference job for Nova Lite", 50000)]},
                        {"ServiceCode": "bedrock", "MaxResults": 100, "NextToken": "n"})
        r = ql.batch_quotas(sq, "Claude Haiku 4.5")
    assert [x["value"] for x in r] == [100, 50000]


def test_query_28_1():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""INSERT INTO cur (billing_period, line_item_line_item_type, product_product_family, line_item_usage_type,
                   line_item_usage_amount, line_item_unblended_cost, product)
                   VALUES ('2026-11', 'Usage', 'Amazon Bedrock', 'USE1-MP:USE1_InputTokenCount_Batch-Units', 1, 10.0,
                           MAP {'model': 'Claude Haiku 4.5'})""")
    df = sqltest.run(con, HERE / "sql/28-01-batch-discount-realized.sql", batch_ratio="0.5").set_index("model")
    h = df.loc["Claude Haiku 4.5"]
    assert h.batch_cost == 10.0 and h.saved_vs_on_demand == 10.0 and 0 < h.batch_share < 1
    assert df.loc["Nova Lite"].batch_cost == 0
