import pathlib
import boto3
import pytest
from botocore.stub import Stubber, ANY
import sqltest
import tenant_profiles
import ce_ai_spend

HERE = pathlib.Path(__file__).resolve().parent
KW = dict(region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")


def test_profiles_idempotent():
    b = boto3.client("bedrock", **KW)
    reg = tenant_profiles.REGISTRY
    first = tenant_profiles.profile_name(*[reg[0][i] for i in (0, 2, 3)])
    with Stubber(b) as s:
        s.add_response("list_inference_profiles", {"inferenceProfileSummaries": [{
            "inferenceProfileName": first, "inferenceProfileArn": "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/aaa",
            "inferenceProfileId": "aaa", "models": [{"modelArn": "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0"}], "status": "ACTIVE", "type": "APPLICATION"}]},
            {"typeEquals": "APPLICATION", "maxResults": 100})
        s.add_response("create_inference_profile",
            {"inferenceProfileArn": "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/bbb", "status": "ACTIVE"},
            {"inferenceProfileName": ANY, "description": ANY, "modelSource": {
                "copyFrom": "arn:aws:bedrock:us-east-1:111122223333:inference-profile/us.amazon.nova-lite-v1:0"}, "tags": ANY})
        out = tenant_profiles.ensure(b, "111122223333", "us-east-1")
    assert len(out) == 2 and all(len(n) <= 64 for n in out)


def test_ce_principal_grouping(capsys):
    ce = boto3.client("ce", **KW)
    tp = {"Start": "2026-11-01", "End": "2026-12-01"}
    flt = {"Dimensions": {"Key": "USAGE_TYPE_GROUP", "Values": ["Bedrock: Inference Model (Token)"]}}
    with Stubber(ce) as s:
        s.add_response("get_cost_and_usage", {"ResultsByTime": [{"TimePeriod": tp, "Total": {}, "Estimated": False, "Groups": [
            {"Keys": ["arn:aws:iam::222233334444:role/companyasaasprod-bedrock-caller"], "Metrics": {"UnblendedCost": {"Amount": "13818.0", "Unit": "USD"}}}]}]},
            {"TimePeriod": tp, "Granularity": "MONTHLY", "Metrics": ["UnblendedCost"], "Filter": flt,
             "GroupBy": [{"Type": "DIMENSION", "Key": "IAM_PRINCIPAL"}]})
        s.add_response("get_cost_and_usage", {"ResultsByTime": [{"TimePeriod": tp, "Total": {}, "Estimated": False, "Groups": [
            {"Keys": ["Claude Haiku 4.5"], "Metrics": {"UnblendedCost": {"Amount": "13818.0", "Unit": "USD"}}}]}]},
            {"TimePeriod": tp, "Granularity": "MONTHLY", "Metrics": ["UnblendedCost"], "Filter": flt,
             "GroupBy": [{"Type": "PRODUCT_ATTRIBUTE", "Key": "model"}]})
        ce_ai_spend.main(["--start", "2026-11-01", "--end", "2026-12-01"], ce=ce)
    assert "companyasaasprod-bedrock-caller" in capsys.readouterr().out


@pytest.fixture(scope="module")
def con():
    return sqltest.companyasaasprod_db()


def test_mechanism_coverage(con):
    df = sqltest.run(con, HERE / "sql/10-01-attribution-mechanism-coverage.sql")
    mech = df.groupby("mechanism").cost.sum()
    assert set(mech.index) == {"tenant_profile", "principal_tags"}   # credits are excluded by line item type
    assert mech["tenant_profile"] > 0.4 * mech[mech > 0].sum()
