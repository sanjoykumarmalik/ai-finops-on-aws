#!/usr/bin/env python3
"""What tier actually served your requests. Chapter 24, Lab 24.1.

Amazon Bedrock publishes runtime metrics in the AWS/Bedrock namespace with the dimensions
ModelId, ServiceTier (what was requested) and ResolvedServiceTier (what served it). Requests
that asked for `reserved` but resolved to `default` overflowed the reservation and were billed
at the Standard rate. This script sums InputTokenCount by (ServiceTier, ResolvedServiceTier)
with one GetMetricData SEARCH expression.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against a live account.
"""
import argparse
import datetime as dt
import json
import sys

import boto3


def query(cw, start, end, metric="InputTokenCount", period=3600):
    expr = (f"SEARCH('{{AWS/Bedrock,ModelId,ServiceTier,ResolvedServiceTier}} "
            f"MetricName=\"{metric}\"', 'Sum', {period})")
    out, token = {}, None
    while True:
        kw = {"MetricDataQueries": [{"Id": "q", "Expression": expr, "ReturnData": True}],
              "StartTime": start, "EndTime": end}
        if token:
            kw["NextToken"] = token
        r = cw.get_metric_data(**kw)
        for res in r["MetricDataResults"]:
            out[res["Label"]] = out.get(res["Label"], 0.0) + sum(res["Values"])
        token = r.get("NextToken")
        if not token:
            return out


def overflow_share(totals):
    """Labels look like '<ModelId> <ServiceTier> <ResolvedServiceTier>'."""
    asked = served_elsewhere = 0.0
    for label, v in totals.items():
        parts = label.split()
        if len(parts) >= 3 and parts[-2] == "reserved":
            asked += v
            if parts[-1] != "reserved":
                served_elsewhere += v
    return served_elsewhere / asked if asked else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args(argv)
    end = dt.datetime.now(dt.timezone.utc)
    totals = query(boto3.client("cloudwatch", region_name=a.region), end - dt.timedelta(days=a.days), end)
    for k, v in sorted(totals.items()):
        print(json.dumps({"series": k, "input_tokens": int(v)}))
    print(json.dumps({"reserved_overflow_share": overflow_share(totals)}))


if __name__ == "__main__":
    sys.exit(main())
