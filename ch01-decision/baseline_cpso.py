#!/usr/bin/env python3
"""First-pass CPSO baseline from AWS Cost Explorer.

Chapter 1, Lab 1.1. Answers: "Roughly what did one successful outcome cost us
last month, counting only the AI service line items?"

This is deliberately crude. It ignores human review, rework and shared
platform cost (Chapter 3 adds them) and attributes all AI spend in the
account to one outcome type. It is the number you replace, not the number
you report.

Status: [TESTED-OFFLINE] with botocore Stubber (see test_baseline_cpso.py).
        [UNTESTED] against a live account for this edition.

Cost: each Cost Explorer API request is billed at USD 0.01 (AWS Price List,
offer AWSCostExplorer, usage type USE1-APIRequest, 2026-12-10). This script
makes 2 + (number of pages) requests, typically 3 to 4 (about USD 0.04).

Usage:
  python3 baseline_cpso.py --start 2026-11-01 --end 2026-12-01 --outcomes 1162480
"""
import argparse
import sys

import boto3

AI_SERVICE_HINTS = ("Bedrock", "SageMaker", "Textract", "Comprehend", "Kendra")


def discover_ai_services(ce, start, end):
    """Return SERVICE dimension values that look like AI services.

    Third-party Bedrock models sold through AWS Marketplace can appear in
    Cost Explorer as their own SERVICE values, so we discover rather than
    hard-code. Review the list the script prints before trusting the total.
    """
    found, token = set(), None
    while True:
        kwargs = {"TimePeriod": {"Start": start, "End": end}, "Dimension": "SERVICE"}
        if token:
            kwargs["NextPageToken"] = token
        resp = ce.get_dimension_values(**kwargs)
        for v in resp["DimensionValues"]:
            if any(h.lower() in v["Value"].lower() for h in AI_SERVICE_HINTS):
                found.add(v["Value"])
        token = resp.get("NextPageToken")
        if not token:
            return sorted(found)


def ai_spend_by_service(ce, start, end, services, metric="UnblendedCost"):
    totals, token = {}, None
    while True:
        kwargs = {
            "TimePeriod": {"Start": start, "End": end},
            "Granularity": "MONTHLY",
            "Metrics": [metric],
            "Filter": {"Dimensions": {"Key": "SERVICE", "Values": services}},
            "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}],
        }
        if token:
            kwargs["NextPageToken"] = token
        resp = ce.get_cost_and_usage(**kwargs)
        for period in resp["ResultsByTime"]:
            for g in period["Groups"]:
                svc = g["Keys"][0]
                totals[svc] = totals.get(svc, 0.0) + float(g["Metrics"][metric]["Amount"])
        token = resp.get("NextPageToken")
        if not token:
            return totals


def main(argv=None, ce=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True, help="inclusive, YYYY-MM-DD")
    ap.add_argument("--end", required=True, help="exclusive, YYYY-MM-DD")
    ap.add_argument("--outcomes", type=int, required=True,
                    help="successful outcomes in the period, from your application (Chapter 2)")
    ap.add_argument("--metric", default="UnblendedCost",
                    choices=["UnblendedCost", "AmortizedCost", "NetUnblendedCost", "NetAmortizedCost"])
    args = ap.parse_args(argv)

    # Cost Explorer is a global API served from us-east-1.
    ce = ce or boto3.client("ce", region_name="us-east-1")
    services = discover_ai_services(ce, args.start, args.end)
    if not services:
        print("No AI services found in the period.", file=sys.stderr)
        return 1
    totals = ai_spend_by_service(ce, args.start, args.end, services, args.metric)
    total = sum(totals.values())

    print(f"Period {args.start} to {args.end} (end exclusive), metric {args.metric}")
    for svc, amt in sorted(totals.items(), key=lambda kv: -kv[1]):
        print(f"  {svc:<55} {amt:>14,.2f} USD")
    print(f"  {'TOTAL AI SERVICE SPEND':<55} {total:>14,.2f} USD")
    print(f"  Successful outcomes: {args.outcomes:,}")
    print(f"  Crude CPSO (AI services only): {total / args.outcomes:.4f} USD per outcome")
    return 0


if __name__ == "__main__":
    sys.exit(main())
