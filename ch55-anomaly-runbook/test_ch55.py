import datetime as dt
import json
import pathlib

import boto3
import pytest
from botocore.stub import Stubber

import runbook as rb
import containment as ct
import sqltest

HERE = pathlib.Path(__file__).resolve().parent
NOW = dt.datetime(2026, 12, 10, 14, 5, tzinfo=dt.timezone.utc)


def test_severity_thresholds():
    assert rb.severity(2_400) == "SEV1" and rb.severity(95.3) == "SEV1"
    assert rb.severity(55) == "SEV2" and rb.severity(20) == "SEV3"


def test_triage_matches_chapter_47_types():
    k, sev, pb = rb.triage({"dimension": "principal", "known_principal": False, "excess_usd_per_hour": 2_400})
    assert k == "leaked or misused credential" and sev == "SEV1" and 48 in pb["chapters"]
    assert rb.triage({"dimension": "model", "deploy_in_window": True, "excess_usd_per_hour": 150})[0] == "routing slip"
    assert rb.triage({"dimension": "feature", "errors_up": True, "excess_usd_per_hour": 55})[:2] == ("retry storm", "SEV2")
    assert rb.triage({"dimension": "tenant", "excess_usd_per_hour": 8})[:2] == ("tenant surge", "SEV3")
    assert rb.triage({"dimension": "principal", "principal": "role/companyasaasprod-agent", "excess_usd_per_hour": 20})[0] \
        == "agent loop storm"
    for p in rb.PLAYBOOKS.values():
        assert {"signal", "owner", "chapters", "contain", "attribute", "fix"} <= set(p)


def test_dry_run_changes_nothing():
    iam = boto3.client("iam", region_name="us-east-1")
    with Stubber(iam):                         # no responses queued: any real call would fail
        assert ct.disable_access_key(iam, "ci-bot", "AKIAEXAMPLE0000000001").startswith("would disable")
        doc = ct.revoke_role_sessions(iam, "companyasaasprod-gateway", now=NOW)
    assert doc["Statement"][0]["Condition"]["DateLessThan"]["aws:TokenIssueTime"] == "2026-12-10T14:05:00Z"


def test_apply_stubbed():
    iam = boto3.client("iam", region_name="us-east-1")
    br = boto3.client("bedrock", region_name="us-east-1")
    sm = boto3.client("sagemaker", region_name="us-east-1")
    job = "arn:aws:bedrock:us-east-1:111122223333:model-invocation-job/abcd1234efgh"
    with Stubber(iam) as si, Stubber(br) as sb, Stubber(sm) as ss:
        si.add_response("put_role_policy", {}, {"RoleName": "companyasaasprod-gateway", "PolicyName": "AWSRevokeOlderSessions",
                                                "PolicyDocument": json.dumps(ct.revoke_policy(NOW))})
        sb.add_response("stop_model_invocation_job", {}, {"jobIdentifier": job})
        ss.add_response("update_inference_component_runtime_config",
                        {"InferenceComponentArn": "arn:aws:sagemaker:us-east-1:111122223333:inference-component/gl-t-0042"},
                        {"InferenceComponentName": "gl-t-0042", "DesiredRuntimeConfig": {"CopyCount": 0}})
        ct.revoke_role_sessions(iam, "companyasaasprod-gateway", now=NOW, apply=True)
        assert ct.stop_batch_job(br, job, apply=True).startswith("stopped")
        assert ct.scale_to_zero(sm, "gl-t-0042", apply=True).startswith("scaled")


def test_top_principals_stubbed():
    logs = boto3.client("logs", region_name="us-east-1")
    row = [{"field": "principal", "value": "arn:aws:iam::111122223333:user/ci-bot"},
           {"field": "modelId", "value": "us.anthropic.claude-sonnet-5-5"}, {"field": "output_tokens", "value": "9120400"}]
    with Stubber(logs) as s:
        s.add_response("start_query", {"queryId": "q-1"})
        s.add_response("get_query_results", {"status": "Running", "results": []})
        s.add_response("get_query_results", {"status": "Complete", "results": [row]})
        out = ct.top_principals(logs, "/companyasaasprod/bedrock/invocations", NOW - dt.timedelta(hours=2), NOW,
                                sleep=lambda s: None)
    assert out[0]["principal"].endswith("user/ci-bot")


def test_query_55_1_ranks_the_change():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("CREATE TABLE c55 AS SELECT * FROM cur LIMIT 0")
    con.execute("""INSERT INTO c55 BY NAME SELECT * FROM (VALUES
      ('Usage', TIMESTAMP '2026-11-26 10:00:00', 'AmazonBedrock', 'USE1-NovaLite-output-tokens', 'role/extract', 40.0),
      ('Usage', TIMESTAMP '2026-12-03 10:00:00', 'AmazonBedrock', 'USE1-NovaLite-output-tokens', 'role/extract', 42.0),
      ('Usage', TIMESTAMP '2026-12-03 11:00:00', 'AmazonBedrockFoundationModels', 'USE1-MP:USE1_OutputTokenCount-Units',
       'user/ci-bot', 2400.0),
      ('Credit', TIMESTAMP '2026-12-03 11:00:00', 'AmazonBedrock', 'x', 'x', -500.0))
      v(line_item_line_item_type, line_item_usage_start_date, line_item_product_code, line_item_usage_type,
        line_item_iam_principal, line_item_unblended_cost)""")
    df = sqltest.run(con, HERE / "sql/55-01-what-changed.sql", cur_table="c55", window_start="2026-12-03 00:00:00",
                     window_end="2026-12-04 00:00:00", min_increase="1", top_n="10")
    assert list(df["principal"]) == ["user/ci-bot", "role/extract"]
    assert df.iloc[1]["increase"] == pytest.approx(2.0) and df.iloc[0]["cost_week_before"] == 0
