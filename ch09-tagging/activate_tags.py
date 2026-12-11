#!/usr/bin/env python3
"""Activate CompanyASaaSProd's cost allocation tags and optionally backfill them.

Chapter 9, Lab 9.1. Run in the management account.

- UpdateCostAllocationTagsStatus accepts at most 20 keys per call.
- A key appears in ListCostAllocationTags only after a resource (or, for
  IAM principal tags, a principal that has called Bedrock) carries it.
- StartCostAllocationTagBackfill applies current activation status back to a
  month start no earlier than twelve months ago, once every 24 hours.
(botocore 1.44.22 Cost Explorer service model documentation, 2026-12-10.)

Status: [TESTED-OFFLINE] with botocore Stubber (test_ch09.py); [UNTESTED] live.
Cost: Cost Explorer API requests are USD 0.01 each (AWS Price List, 2026-12-10).
"""
import argparse
import sys

import boto3

# Keys as they appear in Cost Allocation Tags. Resource tags and IAM principal
# tags share a key namespace in this list; CUR 2.0 adds the source prefix.
COMPANYASAASPROD_KEYS = ["app", "env", "feature", "cost-pool", "owner", "plan", "tenant"]


def discover(ce, wanted):
    found, token = {}, None
    while True:
        kw = {"TagKeys": wanted, "MaxResults": 1000}
        if token:
            kw["NextToken"] = token
        r = ce.list_cost_allocation_tags(**kw)
        for t in r["CostAllocationTags"]:
            found.setdefault(t["TagKey"], []).append((t["Type"], t["Status"]))
        token = r.get("NextToken")
        if not token:
            return found


def activate(ce, keys):
    errors = []
    for i in range(0, len(keys), 20):
        batch = keys[i:i + 20]
        r = ce.update_cost_allocation_tags_status(
            CostAllocationTagsStatus=[{"TagKey": k, "Status": "Active"} for k in batch])
        errors += r.get("Errors", [])
    return errors


def main(argv=None, ce=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--keys", nargs="*", default=COMPANYASAASPROD_KEYS)
    ap.add_argument("--backfill-from", help="YYYY-MM-01, within the last 12 months")
    a = ap.parse_args(argv)
    ce = ce or boto3.client("ce", region_name="us-east-1")
    found = discover(ce, a.keys)
    missing = [k for k in a.keys if k not in found]
    for k in a.keys:
        print(f"{k:<10} {found.get(k, 'NOT YET SEEN: tag a resource or principal first')}")
    present = [k for k in a.keys if k in found]
    errs = activate(ce, present) if present else []
    for e in errs:
        print("ERROR", e, file=sys.stderr)
    if a.backfill_from:
        # The API wants an ISO 8601 timestamp (minimum 20 characters), not a bare date.
        start = a.backfill_from if "T" in a.backfill_from else f"{a.backfill_from}T00:00:00Z"
        r = ce.start_cost_allocation_tag_backfill(BackfillFrom=start)
        print("backfill:", r["BackfillRequest"]["BackfillStatus"], "from", a.backfill_from)
    return 1 if (missing or errs) else 0


if __name__ == "__main__":
    sys.exit(main())
