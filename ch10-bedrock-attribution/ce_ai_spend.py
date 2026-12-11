#!/usr/bin/env python3
"""Bedrock spend by IAM principal and by model from Cost Explorer.

Chapter 10, Lab 10.1. Uses two Cost Explorer capabilities documented in the
botocore 1.44.22 Cost Explorer model and the AWS Cost Management "AI cost
dashboard" page (retrieved 2026-12-10):
  - GroupBy DIMENSION IAM_PRINCIPAL, allowed only when the request filters on an
    AI usage type group, e.g. USAGE_TYPE_GROUP = "Bedrock: Inference Model (Token)",
    and only as the single GroupBy. Cost Explorer strips the session name from
    assumed-role ARNs (it keeps it for IAM Identity Center sessions).
  - GroupBy PRODUCT_ATTRIBUTE with Key "model".
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] live.
Cost: USD 0.01 per Cost Explorer API request.
"""
import argparse

import boto3

AI_GROUP = "Bedrock: Inference Model (Token)"


def spend(ce, start, end, group_by, metric="UnblendedCost"):
    out, token = {}, None
    while True:
        kw = {"TimePeriod": {"Start": start, "End": end}, "Granularity": "MONTHLY", "Metrics": [metric],
              "Filter": {"Dimensions": {"Key": "USAGE_TYPE_GROUP", "Values": [AI_GROUP]}},
              "GroupBy": [group_by]}
        if token:
            kw["NextPageToken"] = token
        r = ce.get_cost_and_usage(**kw)
        for period in r["ResultsByTime"]:
            for g in period["Groups"]:
                out[g["Keys"][0]] = out.get(g["Keys"][0], 0.0) + float(g["Metrics"][metric]["Amount"])
        token = r.get("NextPageToken")
        if not token:
            return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def main(argv=None, ce=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--metric", default="UnblendedCost")
    a = ap.parse_args(argv)
    ce = ce or boto3.client("ce", region_name="us-east-1")
    for title, gb in [("by IAM principal", {"Type": "DIMENSION", "Key": "IAM_PRINCIPAL"}),
                      ("by model", {"Type": "PRODUCT_ATTRIBUTE", "Key": "model"})]:
        print(f"Bedrock token spend {title}, {a.start} to {a.end} ({a.metric})")
        for k, v in spend(ce, a.start, a.end, gb, a.metric).items():
            print(f"  {k:<80} {v:>12,.2f}")


if __name__ == "__main__":
    main()
