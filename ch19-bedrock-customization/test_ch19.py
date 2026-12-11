import json
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import bedrock_customization_cost as bcc
import customization_job as cj
import prepare_dataset as pd_
import sqltest
from tiered_prices import Tiers

KW = dict(region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
HERE = pathlib.Path(__file__).resolve().parent


def test_training_cost_and_limits():
    t = Tiers()
    assert bcc.training_cost(t, "nova-lite", 20_000, 7_000, 2) == pytest.approx(560.0)
    assert bcc.training_cost(t, "nova-2-lite", 20_000, 7_000, 2) == pytest.approx(1058.4)
    with pytest.raises(ValueError):
        bcc.training_cost(t, "nova-lite", 20_001, 7_000, 2)
    with pytest.raises(ValueError):
        bcc.training_cost(t, "nova-lite", 100, 40_000, 2)
    life = bcc.lifecycle(t, "nova-lite")
    assert life["runs"] == 4 and life["storage_total"] == pytest.approx(1.95 * 2 * 24)


def _rec(i, tenant, text=None, good=True, when="2026-11-01"):
    return {"invoice_id": f"inv-{i}", "tenant_id": tenant, "ocr_text": text or f"INVOICE {i} total {i}.00",
            "corrected_json": json.dumps({"invoice_number": str(i)}) if good else "{bad", "reviewed_at": when}


def test_dataset_rules():
    recs = [_rec(i, "t-companyb") for i in range(70)] + [_rec(i, "t-companyd") for i in range(100, 130)]
    recs += [_rec(999, "t-companyc", good=False), _rec(1000, "t-companyc", text="INVOICE 5 total 5.00", when="2026-12-01")]
    train, val, s = pd_.build(recs, tenant_cap=0.4, validation=0.1)
    assert s["dropped"]["bad_json"] == 1 and s["dropped"]["duplicate"] == 1
    assert max(s["per_tenant"].values()) <= int(0.4 * 100)
    r = train[0]
    assert r["schemaVersion"] == "bedrock-conversation-2024"
    assert [m["role"] for m in r["messages"]] == ["user", "assistant"]
    assert len(train) + len(val) == sum(s["per_tenant"].values())


def test_start_job_is_tagged_and_capped():
    br = boto3.client("bedrock", **KW)
    st = Stubber(br)
    expected_tags = cj.tags("extraction", "v3-2026-12")
    st.add_response("create_model_customization_job", {"jobArn": "arn:aws:bedrock:us-east-1:1:model-customization-job/x"},
                    {"jobName": "j", "customModelName": "companyasaasprod-extract-v3-2026-12", "roleArn": "r",
                     "baseModelIdentifier": cj.BASE, "customizationType": "FINE_TUNING",
                     "hyperParameters": {"epochCount": "2", "learningRate": "0.00001", "learningRateWarmupSteps": "10"},
                     "trainingDataConfig": {"s3Uri": "s3://b/t"}, "validationDataConfig": {"validators": [{"s3Uri": "s3://b/v"}]},
                     "outputDataConfig": {"s3Uri": "s3://b/o"}, "jobTags": expected_tags, "customModelTags": expected_tags,
                     "clientRequestToken": ANY})
    with st:
        arn = cj.start(br, name="j", role_arn="r", train_uri="s3://b/t", val_uri="s3://b/v", out_uri="s3://b/o",
                       model_version="v3-2026-12", est_usd=560, max_usd=1000)
    assert arn.endswith("/x")
    with pytest.raises(SystemExit):
        cj.start(br, name="j", role_arn="r", train_uri="t", val_uri="v", out_uri="o",
                 model_version="v", est_usd=1500, max_usd=1000)


def test_deploy_and_retire():
    br = boto3.client("bedrock", **KW)
    st = Stubber(br)
    st.add_response("create_custom_model_deployment", {"customModelDeploymentArn": "arn:aws:bedrock:us-east-1:111122223333:custom-model-deployment/xyz"},
                    {"modelDeploymentName": "companyasaasprod-extract-v3", "modelArn": "arn:aws:bedrock:us-east-1:111122223333:custom-model/abc",
                     "description": ANY, "tags": cj.tags("extraction", "v3"), "clientRequestToken": ANY})
    st.add_response("delete_custom_model_deployment", {}, {"customModelDeploymentIdentifier": "arn:aws:bedrock:us-east-1:111122223333:custom-model-deployment/xyz"})
    st.add_response("delete_custom_model", {}, {"modelIdentifier": "arn:aws:bedrock:us-east-1:111122223333:custom-model/abc"})
    with st:
        assert cj.deploy(br, "arn:aws:bedrock:us-east-1:111122223333:custom-model/abc", "v3") == "arn:aws:bedrock:us-east-1:111122223333:custom-model-deployment/xyz"
        cj.retire(br, "arn:aws:bedrock:us-east-1:111122223333:custom-model-deployment/xyz", "arn:aws:bedrock:us-east-1:111122223333:custom-model/abc")
    st.assert_no_pending_responses()


def test_lifecycle_query():
    con = sqltest.companyasaasprod_db()
    base = con.execute("SELECT * FROM cur LIMIT 1").fetchdf()
    rows = [("USE1-NovaLite-Customization-Training", 280_000, 560.0, "v3"),
            ("USE1-NovaLite-Customization-Storage", 1, 1.95, "v3"),
            ("USE1-NovaLite-input-tokens-custom-model", 2_000_000, 120.0, "v3"),
            ("USE1-NovaLite-Customization-Storage", 1, 1.95, None)]
    for ut, amt, cost, ver in rows:
        tags = "MAP {'resourceTags/model_version': '" + ver + "'}" if ver else "MAP {'accountTag/env': 'prod'}"
        con.execute(f"""INSERT INTO cur (billing_period, line_item_product_code, line_item_line_item_type,
                        line_item_usage_type, line_item_usage_amount, line_item_unblended_cost, tags)
                        VALUES ('2026-11', 'AmazonBedrock', 'Usage', '{ut}', {amt}, {cost}, {tags})""")
    df = sqltest.run(con, HERE / "sql/19-01-custom-model-lifecycle-cost.sql")
    got = {(r.model_version, r.stage): r.cost for r in df.itertuples()}
    assert got[("v3", "training")] == 560.0 and got[("v3", "inference")] == 120.0
    assert got[("(untagged)", "storage")] == 1.95
    assert not base.empty
