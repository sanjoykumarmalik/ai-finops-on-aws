import json
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import governance as gv
import model_gate as mg
import sqltest

HERE = pathlib.Path(__file__).resolve().parent
APPROVED = ["us.anthropic.claude-haiku-4-5-20251001-v1:0", "us.amazon.nova-lite-v1:0", "us.anthropic.claude-sonnet-5-5",
            "us.anthropic.claude-haiku-5-5", "amazon.titan-embed-text-v2:0", "amazon.rerank-v1:0"]


def test_decision_rights():
    a = {d: gv.approver(d) for d in gv.DECISIONS}
    assert all(a[d] == "feature owner" for d, v in gv.DECISIONS.items() if v[2])        # reversible -> owner
    assert a["buy 6-month Provisioned Throughput, one model unit"] == "CFO"
    assert a["buy a 3-year Compute Savings Plan, USD 0.56/h"] == "FinOps and finance"


def test_waiting_has_a_price():
    d = "promote a model to 100% after its canary passed"
    assert gv.expected_cost(d, "architecture review") - gv.expected_cost(d, "feature owner") > 1_000


def test_model_gate():
    mid = "us.anthropic.claude-haiku-5-5"
    ev = {"price_rows": 2, "eval_report": "s3://x", "canary_plan": "c", "rollback_model": "claude-haiku-4-5",
          "decision_id": "D-2026-031", "third_party": True,
          "alarms": [f"bedrock-{m}-us.anthropic.claude-haiku-5-5-anomaly" for m in ("InputTokenCount", "OutputTokenCount")]}
    assert mg.check_model(mid, ev) == ["security sign-off on the provider's terms"]
    ev["security_signoff"] = "SEC-88"
    assert mg.check_model(mid, ev) == []
    assert "inference profile geography (Chapter 29)" in mg.check_model("eu.amazon.nova-lite-v1:0", ev)


def test_scp_content_and_size():
    doc = json.loads(mg.approved_scp(APPROVED))
    st = doc["Statement"][0]
    assert st["Effect"] == "Deny" and "bedrock:InvokeModel" in st["Action"]
    assert "arn:aws:bedrock:*::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0" in st["NotResource"]
    assert "arn:aws:bedrock:*:*:inference-profile/us.anthropic.claude-haiku-4-5-20251001-v1:0" in st["NotResource"]
    with pytest.raises(ValueError):
        mg.approved_scp([f"us.vendor.model-{i:03d}-with-a-long-name-v1:0" for i in range(60)])


def test_attach_stubbed():
    org = boto3.client("organizations", region_name="us-east-1")
    text = mg.approved_scp(APPROVED)
    with Stubber(org) as s:
        s.add_response("create_policy", {"Policy": {"PolicySummary": {"Id": "p-abcd1234"}, "Content": text}},
                       {"Name": "companyasaasprod-approved-models", "Description": ANY,
                        "Type": "SERVICE_CONTROL_POLICY", "Content": text})
        s.add_response("attach_policy", {}, {"PolicyId": "p-abcd1234", "TargetId": "ou-sbx1-sandbox1"})
        assert mg.attach(org, text, "ou-sbx1-sandbox1") == "p-abcd1234"


def test_query_51_1():
    con = sqltest.companyasaasprod_db(scale=0.002)
    weeks = []
    for i in range(10):
        wk = f"DATE '2026-09-07' + INTERVAL '{7 * i}' DAY"
        weeks.append(f"('extraction', CAST({wk} AS TIMESTAMP), {0.0110 if i < 5 else 0.0099})")
        weeks.append(f"('assistant', CAST({wk} AS TIMESTAMP), {0.0070 if i < 5 else 0.0021})")
    con.execute("CREATE TABLE wk AS SELECT * FROM (VALUES " + ",".join(weeks) + ") v(feature, week, cpso)")
    con.execute("CREATE TABLE dl AS SELECT * FROM (VALUES ('D-1','extraction','ana',0.80,DATE '2026-10-13'),"
                "('D-2','assistant','raj',0.30,DATE '2026-10-13')) v(decision_id, feature, owner, expected_multiplier, effective_date)")
    df = sqltest.run(con, HERE / "sql/51-01-decision-log-accuracy.sql", weekly_table="wk", decisions_table="dl",
                     tolerance="0.1").set_index("decision_id")
    assert df.loc["D-1", "realized_multiplier"] == pytest.approx(0.9) and df.loc["D-1", "status"] == "review"
    assert df.loc["D-2", "status"] == "as expected"
