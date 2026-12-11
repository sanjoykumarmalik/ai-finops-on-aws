#!/usr/bin/env python3
"""Create (idempotently) one application inference profile per
(enterprise tenant, feature, model) from a small registry.

Chapter 10, Lab 10.1. CompanyASaaSProd creates application inference profiles only
for tenants on the Enterprise plan (Section 10.4): a handful of resources,
each tagged with tenant, plan, feature, app, cost-pool.

Status: [TESTED-OFFLINE] with botocore Stubber (test_ch10.py); [UNTESTED] live.
API: bedrock CreateInferenceProfile / ListInferenceProfiles (botocore 1.44.22).
"""
import argparse
import json
import sys

import boto3

REGISTRY = [
    # tenant,   plan,        feature,      system profile to copy
    ("t-companyb", "enterprise", "extraction", "us.anthropic.claude-haiku-4-5-20251001-v1:0"),
    ("t-companyb", "enterprise", "assistant",  "us.amazon.nova-lite-v1:0"),
]


def profile_name(tenant, feature, source_id):
    short = source_id.split(".")[-1].split("-v")[0].replace(".", "")[:24]
    return f"ll-{feature}-{tenant}-{short}"[:64]


def existing(bedrock):
    names, token = {}, None
    while True:
        kw = {"typeEquals": "APPLICATION", "maxResults": 100}
        if token:
            kw["nextToken"] = token
        r = bedrock.list_inference_profiles(**kw)
        for p in r["inferenceProfileSummaries"]:
            names[p["inferenceProfileName"]] = p["inferenceProfileArn"]
        token = r.get("nextToken")
        if not token:
            return names


def ensure(bedrock, account_id, region, registry=REGISTRY):
    have = existing(bedrock)
    out = {}
    for tenant, plan, feature, source in registry:
        name = profile_name(tenant, feature, source)
        if name in have:
            out[name] = have[name]
            continue
        r = bedrock.create_inference_profile(
            inferenceProfileName=name,
            description=f"CompanyASaaSProd {feature} for {tenant} on {plan} plan",
            modelSource={"copyFrom": f"arn:aws:bedrock:{region}:{account_id}:inference-profile/{source}"},
            tags=[{"key": "app", "value": "companyasaasprod"}, {"key": "tenant", "value": tenant},
                  {"key": "plan", "value": plan}, {"key": "feature", "value": feature},
                  {"key": "cost-pool", "value": "direct-model"}],
        )
        out[name] = r["inferenceProfileArn"]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args()
    account = boto3.client("sts").get_caller_identity()["Account"]
    print(json.dumps(ensure(boto3.client("bedrock", region_name=a.region), account, a.region), indent=2))


if __name__ == "__main__":
    sys.exit(main())
