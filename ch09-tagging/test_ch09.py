import json, pathlib
import boto3
import pytest
from botocore.stub import Stubber
import sqltest
import activate_tags

HERE = pathlib.Path(__file__).resolve().parent


def test_activate_and_report_missing(capsys):
    ce = boto3.client("ce", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
    with Stubber(ce) as s:
        s.add_response("list_cost_allocation_tags", {"CostAllocationTags": [
            {"TagKey": "feature", "Type": "UserDefined", "Status": "Inactive"},
            {"TagKey": "plan", "Type": "UserDefined", "Status": "Inactive"}]},
            {"TagKeys": ["feature", "plan", "tenant"], "MaxResults": 1000})
        s.add_response("update_cost_allocation_tags_status", {"Errors": []},
            {"CostAllocationTagsStatus": [{"TagKey": "feature", "Status": "Active"},
                                          {"TagKey": "plan", "Status": "Active"}]})
        s.add_response("start_cost_allocation_tag_backfill",
            {"BackfillRequest": {"BackfillFrom": "2026-01-01T00:00:00Z", "BackfillStatus": "PROCESSING"}},
            {"BackfillFrom": "2026-01-01T00:00:00Z"})
        rc = activate_tags.main(["--keys", "feature", "plan", "tenant", "--backfill-from", "2026-01-01"], ce=ce)
    out = capsys.readouterr().out
    assert rc == 1 and "tenant     NOT YET SEEN" in out and "PROCESSING" in out


@pytest.fixture(scope="module")
def con():
    return sqltest.companyasaasprod_db()


def test_untagged_ai_cost_finds_textract(con):
    df = sqltest.run(con, HERE / "sql/09-01-untagged-ai-cost.sql")
    assert df.iloc[0].line_item_product_code == "AmazonTextract"


def test_scp_require_tags_json():
    p = json.loads((HERE / "scp-require-ai-tags.json").read_text())
    assert {s["Sid"] for s in p["Statement"]} >= {"RequireFeatureTagOnAiResources", "RequireCostPoolTagOnAiResources"}
