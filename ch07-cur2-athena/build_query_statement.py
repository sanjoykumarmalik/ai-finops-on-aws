#!/usr/bin/env python3
"""Build a CUR 2.0 QueryStatement that selects every column valid for the
table configuration you choose, by asking the Data Exports GetTable API.

Chapter 7, Lab 7.1, step 1. Hand-written column lists break when AWS adds or
renames columns; this asks the service instead.

Status: [TESTED-OFFLINE] with botocore Stubber (test_ch07.py); [UNTESTED] live.
Permissions: bcm-data-exports:GetTable. Data Exports is served from us-east-1.

Usage:
  python3 build_query_statement.py --out query.sql \
     --prop TIME_GRANULARITY=HOURLY --prop INCLUDE_RESOURCES=TRUE \
     --prop INCLUDE_SPLIT_COST_ALLOCATION_DATA=TRUE --prop INCLUDE_IAM_PRINCIPAL_DATA=TRUE
"""
import argparse
import json

import boto3

TABLE = "COST_AND_USAGE_REPORT"


def build(client, props):
    resp = client.get_table(TableName=TABLE, TableProperties=props)
    cols = [c["Name"] for c in resp["Schema"]]
    return f"SELECT {', '.join(cols)} FROM {TABLE}", cols


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prop", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    props = dict(p.split("=", 1) for p in args.prop)
    client = boto3.client("bcm-data-exports", region_name="us-east-1")
    stmt, cols = build(client, props)
    open(args.out, "w").write(stmt)
    json.dump(props, open(args.out + ".props.json", "w"), indent=2)
    print(f"{len(cols)} columns -> {args.out}")


if __name__ == "__main__":
    main()
