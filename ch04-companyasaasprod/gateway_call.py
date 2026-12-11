#!/usr/bin/env python3
"""CompanyASaaSProd AI gateway: one attributable Bedrock call.

Chapter 4, Lab 4.1. Shows the three attribution mechanisms CompanyASaaSProd uses
together (Chapter 10 compares them in depth):

  1. IAM session tags (plan, feature) on the assumed caller role
     -> CUR 2.0 tags column as iamPrincipal/plan, iamPrincipal/feature
        (requires the "Include caller identity (IAM principal) allocation data"
         export option and activated cost allocation tags)
  2. Application inference profile per enterprise tenant
     -> CUR 2.0 tags column as resourceTags/<key> (after tag activation)
  3. requestMetadata (tenant_id, trace_id, outcome_type)
     -> model invocation logs only; never CUR or Cost Explorer

Status: request shapes [TESTED-OFFLINE] with botocore Stubber
(test_gateway_call.py). Live execution [UNTESTED].
"""
import argparse
import json
import uuid

import boto3

ENTERPRISE_PROFILES = {
    # tenant_id -> application inference profile ARN (from the Lab 4.1 stack output)
}
SHARED_PROFILE_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"


def caller_session(sts, role_arn, plan, feature):
    creds = sts.assume_role(
        RoleArn=role_arn,
        RoleSessionName=f"companyasaasprod-{feature}-{plan}",
        DurationSeconds=900,
        Tags=[{"Key": "plan", "Value": plan}, {"Key": "feature", "Value": feature}],
    )["Credentials"]
    return boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
    )


def extract(brt, *, tenant_id, plan, invoice_text, trace_id, profiles=None):
    profiles = ENTERPRISE_PROFILES if profiles is None else profiles
    model_id = profiles.get(tenant_id, SHARED_PROFILE_ID)
    resp = brt.converse(
        modelId=model_id,
        system=[{"text": "Extract the invoice as JSON."}],
        messages=[{"role": "user", "content": [{"text": invoice_text}]}],
        inferenceConfig={"maxTokens": 1500, "temperature": 0},
        requestMetadata={
            "app": "companyasaasprod",
            "tenant_id": tenant_id,          # an opaque ID, never a customer name or email
            "plan": plan,
            "feature": "extraction",
            "outcome_type": "invoice_posted",
            "trace_id": trace_id,
        },
    )
    return model_id, resp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--caller-role-arn", required=True)
    ap.add_argument("--tenant-id", default="t-companyb")
    ap.add_argument("--plan", default="enterprise")
    ap.add_argument("--companyb-profile-arn", help="CompanyBExtractionProfileArn stack output")
    ap.add_argument("--region", default="us-east-1")
    args = ap.parse_args()

    profiles = {"t-companyb": args.companyb_profile_arn} if args.companyb_profile_arn else {}
    sess = caller_session(boto3.client("sts", region_name=args.region),
                          args.caller_role_arn, args.plan, "extraction")
    brt = sess.client("bedrock-runtime", region_name=args.region)
    sample = ("ACME PAPER SUPPLY  Invoice INV-20931  Date 2026-11-28\n"
              "2 x A4 paper boxes @ 41.50 = 83.00\nSubtotal 83.00  Tax 6.64  Total 89.64 USD")
    trace_id = f"1-{uuid.uuid4().hex[:8]}-{uuid.uuid4().hex[:24]}"
    model_id, resp = extract(brt, tenant_id=args.tenant_id, plan=args.plan,
                             invoice_text=sample, trace_id=trace_id, profiles=profiles)
    print(json.dumps({"model_id": model_id, "trace_id": trace_id,
                      "usage": resp["usage"], "latencyMs": resp["metrics"]["latencyMs"],
                      "stopReason": resp["stopReason"]}, indent=2))


if __name__ == "__main__":
    main()
