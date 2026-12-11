#!/usr/bin/env python3
"""List the destination Regions of every system-defined inference profile CompanyASaaSProd may call, and flag
profiles that can process outside a tenant's allowed Regions. Chapter 29.

A profile's `models` list holds one foundation-model ARN per destination Region. A global profile's
model ARN has no Region (arn:aws:bedrock:::foundation-model/...), meaning any supported commercial
Region. Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] live.
Usage: python3 profile_audit.py --allowed us-east-1,us-east-2,us-west-2
"""
import argparse
import json

import boto3

GLOBAL = "any-commercial-region"


def destinations(profile):
    regions = set()
    for m in profile["models"]:
        r = m["modelArn"].split(":")[3]
        regions.add(r or GLOBAL)
    return regions


def audit(br, allowed, prefixes=("us.", "global.")):
    out, token = [], None
    while True:
        kw = {"typeEquals": "SYSTEM_DEFINED", "maxResults": 100}
        if token:
            kw["nextToken"] = token
        r = br.list_inference_profiles(**kw)
        for p in r["inferenceProfileSummaries"]:
            if not p["inferenceProfileId"].startswith(prefixes):
                continue
            d = destinations(p)
            out.append({"profile": p["inferenceProfileId"], "destinations": sorted(d),
                        "outside_allowed": sorted(d - set(allowed))})
        token = r.get("nextToken")
        if not token:
            return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--allowed", default="us-east-1,us-east-2,us-west-2")
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args(argv)
    br = boto3.client("bedrock", region_name=a.region)
    print(json.dumps(audit(br, a.allowed.split(",")), indent=2))


if __name__ == "__main__":
    main()
