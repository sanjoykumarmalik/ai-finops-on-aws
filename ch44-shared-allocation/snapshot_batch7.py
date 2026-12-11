#!/usr/bin/env python3
"""Build common/pricing/batch7-us-east-1-2026-12-10.json for Chapters 44 to 52 from the public Price List.

Offers (us-east-1 index.csv): AmazonECS (Fargate), AWSELB (Application Load Balancer), AmazonVPC (interface
endpoints), AmazonEC2 (NAT gateway rows only), AmazonCloudWatch (alarms, metrics, API requests, logs),
AWSCostExplorer (API requests), AmazonQuickSight (readers, authors, SPICE), awskms, AWSCloudTrail, comprehend
(PII detection). AWS Budgets and Cost Anomaly Detection have no Price List offer: their prices come from
their pricing pages (Chapters 47 and 48).
Pass a directory holding <Offer>.csv files, or omit it to stream them from the Price List. The AmazonEC2 file
is several GB; when streaming, only NAT gateway rows are kept.
Status: [TESTED-OFFLINE]; ran on 2026-12-10.
"""
import csv
import io
import json
import pathlib
import re
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "common/pricing/batch7-us-east-1-2026-12-10.json"
URL = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{}/current/us-east-1/index.csv"
# offer: (usage-type regex, required column values)
FILTERS = {
    "AmazonECS": (r"^USE1-Fargate-(ARM-)?(vCPU-Hours:perCPU|GB-Hours)$", {}),
    "AWSELB": (r"^(LoadBalancerUsage|LCUUsage)$", {"Product Family": "Load Balancer-Application",
                                                   "Location Type": "AWS Region"}),
    "AmazonVPC": (r"^USE1-VpcEndpoint-(Hours|Bytes)$", {}),
    "AmazonEC2": (r"^NatGateway-(Hours|Bytes)$", {}),
    "AmazonCloudWatch": (r"^(CW:(AlarmMonitorUsage|HighResAlarmMonitorUsage|CompositeAlarmMonitorUsage|"
                         r"MetricMonitorUsage|Requests)|USE1-(DataProcessing-Bytes|TimedStorage-ByteHrs))$", {}),
    "AWSCostExplorer": (r"^USE1-APIRequest$", {}),
    "AmazonQuickSight": (r"^USE1-(Reader-Enterprise-Month|Reader-Pro-Enterprise-Month|Author-Pro-Enterprise-Month|"
                         r"QS-Enterprise-SPICE)$", {}),
    "awskms": (r"^us-east-1-KMS-(Keys|Requests)$", {}),
    "AWSCloudTrail": (r"^USE1-(DataEventsRecorded|PaidEventsRecorded)$", {}),
    "comprehend": (r"^USE1-(DetectPiiEntities|ContainsPiiEntities)$", {}),
}


def rows_from(lines, rx, require=None):
    it = iter(lines)
    meta = {}
    for _ in range(5):
        k, v = next(csv.reader([next(it)]))[:2]
        meta[k] = v
    rx = re.compile(rx)
    out = []
    for r in csv.DictReader(it):
        ut = r.get("usageType", "")
        if r.get("TermType") != "OnDemand" or not rx.search(ut):
            continue
        if any(r.get(c) != v for c, v in (require or {}).items()):
            continue
        out.append({"usagetype": ut, "unit": r["Unit"], "usd_per_unit": float(r["PricePerUnit"]),
                    "description": r["PriceDescription"], "begin_range": r["StartingRange"] or "0",
                    "end_range": r["EndingRange"] or "Inf", "model": None})
    dedup = {(x["usagetype"], x["begin_range"]): x for x in out}
    return meta, sorted(dedup.values(), key=lambda x: (x["usagetype"], float(x["begin_range"])))


def open_lines(offer, src):
    if src:
        return open(pathlib.Path(src) / f"{offer}.csv", newline="")
    return io.TextIOWrapper(urllib.request.urlopen(URL.format(offer)), encoding="utf-8")


def main(src=None, out=OUT):
    snap = {"region": "us-east-1", "retrieved_utc": "2026-12-10", "currency": "USD",
            "note": "Batch 7 (Chapters 44 to 52). OnDemand rows only.", "offers": {}}
    for offer, (rx, req) in FILTERS.items():
        with open_lines(offer, src) as f:
            meta, rows = rows_from(f, rx, req)
        snap["offers"][offer] = {"version": meta["Version"], "source": URL.format(offer), "rows": rows}
    pathlib.Path(out).write_text(json.dumps(snap, indent=1))
    return {k: (v["version"], len(v["rows"])) for k, v in snap["offers"].items()}


if __name__ == "__main__":
    print(main(sys.argv[1] if len(sys.argv) > 1 else None))
