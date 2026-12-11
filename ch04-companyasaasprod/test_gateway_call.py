"""Validates request shapes against the botocore model. Responses are [SIMULATED OUTPUT].
Run: python3 -m pytest ch04-companyasaasprod -q
"""
import boto3
from botocore.stub import Stubber, ANY

import gateway_call

KW = dict(region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")


def test_enterprise_tenant_uses_application_profile():
    brt = boto3.client("bedrock-runtime", **KW)
    arn = "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/abc123"
    with Stubber(brt) as s:
        s.add_response("converse", {
            "output": {"message": {"role": "assistant", "content": [{"text": "{}"}]}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": 61, "outputTokens": 40, "totalTokens": 101},
            "metrics": {"latencyMs": 812}},
            {"modelId": arn, "system": ANY, "messages": ANY, "inferenceConfig": ANY,
             "requestMetadata": ANY})
        model_id, resp = gateway_call.extract(brt, tenant_id="t-companyb", plan="enterprise",
                                              invoice_text="x", trace_id="1-a-b",
                                              profiles={"t-companyb": arn})
    assert model_id == arn and resp["usage"]["totalTokens"] == 101


def test_long_tail_tenant_uses_shared_profile():
    brt = boto3.client("bedrock-runtime", **KW)
    with Stubber(brt) as s:
        s.add_response("converse", {
            "output": {"message": {"role": "assistant", "content": [{"text": "{}"}]}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": 61, "outputTokens": 40, "totalTokens": 101},
            "metrics": {"latencyMs": 790}})
        model_id, _ = gateway_call.extract(brt, tenant_id="t-0391", plan="starter",
                                           invoice_text="x", trace_id="1-a-b", profiles={})
    assert model_id == gateway_call.SHARED_PROFILE_ID


def test_assume_role_with_session_tags_shape():
    sts = boto3.client("sts", **KW)
    with Stubber(sts) as s:
        s.add_response("assume_role", {"Credentials": {
            "AccessKeyId": "AKIAEXAMPLEEXAMPLE12", "SecretAccessKey": "x" * 40,
            "SessionToken": "t" * 40, "Expiration": "2026-12-10T06:00:00Z"}},
            {"RoleArn": "arn:aws:iam::111122223333:role/companyasaasprod-bedrock-caller",
             "RoleSessionName": "companyasaasprod-extraction-starter", "DurationSeconds": 900,
             "Tags": [{"Key": "plan", "Value": "starter"}, {"Key": "feature", "Value": "extraction"}]})
        gateway_call.caller_session(sts, "arn:aws:iam::111122223333:role/companyasaasprod-bedrock-caller",
                                    "starter", "extraction")
