#!/usr/bin/env python3
"""List this account's Bedrock batch inference quotas from Service Quotas. Chapter 28.

The User Guide names the quotas (minimum records per job, records per job, records per input file,
input file size, job size) but gives no values; they are per model and adjustable in some cases.
batch_planner.split_jobs() needs the minimum and maximum records per job.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] live.
Usage: python3 quota_lookup.py --model "Claude Haiku 4.5"
"""
import argparse
import json

import boto3


def batch_quotas(sq, model_name=None):
    out, token = [], None
    while True:
        kw = {"ServiceCode": "bedrock", "MaxResults": 100}
        if token:
            kw["NextToken"] = token
        r = sq.list_service_quotas(**kw)
        for q in r["Quotas"]:
            name = q["QuotaName"]
            if "batch inference" in name.lower() and (model_name is None or model_name.lower() in name.lower()):
                out.append({"name": name, "value": q["Value"], "adjustable": q["Adjustable"], "code": q["QuotaCode"]})
        token = r.get("NextToken")
        if not token:
            return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args(argv)
    print(json.dumps(batch_quotas(boto3.client("service-quotas", region_name=a.region), a.model), indent=2))


if __name__ == "__main__":
    main()
