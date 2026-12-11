#!/usr/bin/env python3
"""Add Amazon Bedrock rows for OpenAI's open-weight gpt-oss models to the batch5 snapshot (Chapter 37).

Source: the AmazonBedrock Price List CSV for us-east-1 (offer 20261204184017, the one the batch4 snapshot used):
  https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/current/us-east-1/index.csv
Keeps OnDemand rows whose usage type is USE1-gpt-oss-{20b,120b}-{input,output}-tokens[-flex|-priority|-batch].
Status: [TESTED-OFFLINE]; ran against the downloaded CSV on 2026-12-10.
"""
import csv
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SNAP = ROOT / "common/pricing/batch5-us-east-1-2026-12-10.json"
RE = re.compile(r"^USE1-gpt-oss-(20b|120b)-(input|output)-tokens(-flex|-priority|-batch)?$")


def oss_rows(lines):
    it = iter(lines)
    meta = {}
    for _ in range(5):
        k, v = next(csv.reader([next(it)]))[:2]
        meta[k] = v
    reader = csv.DictReader(it)
    rows = []
    for r in reader:
        ut = r["usageType"]
        if r["TermType"] == "OnDemand" and RE.match(ut):
            rows.append({"usagetype": ut, "unit": r["Unit"], "usd_per_unit": float(r["PricePerUnit"]),
                         "description": r["PriceDescription"], "begin_range": r["StartingRange"],
                         "end_range": r["EndingRange"], "model": RE.match(ut).group(1)})
    return meta, sorted(rows, key=lambda r: r["usagetype"])


def main(csv_path, snap_path=SNAP):
    with open(csv_path, newline="") as f:
        meta, rows = oss_rows(f)
    snap = json.loads(pathlib.Path(snap_path).read_text())
    snap["offers"]["AmazonBedrock"] = {"version": meta["Version"], "rows": rows,
                                       "source": "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/"
                                                 "AmazonBedrock/current/us-east-1/index.csv (gpt-oss rows only)"}
    pathlib.Path(snap_path).write_text(json.dumps(snap, indent=1))
    return meta["Version"], len(rows)


if __name__ == "__main__":
    print(main(sys.argv[1]))
