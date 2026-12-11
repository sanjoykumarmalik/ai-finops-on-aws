#!/usr/bin/env python3
"""Build common/pricing/batch5-us-east-1-2026-12-10.json from the AWS Price List bulk API.
Chapter 31 (used by Chapters 31 to 37).

Keeps, for us-east-1:
  AmazonSageMaker   OnDemand Host, AsyncInf, Tsform (batch transform) rows for INSTANCES, serverless
                    inference (ServerlessInf, ProvisionedConcurrency) and endpoint data in/out
  AmazonEC2         OnDemand BoxUsage rows for EC2_INSTANCES (Linux, Shared tenancy, no license, Used)
  AWSMachineLearningSavingsPlans  SageMaker Savings Plans rates for the SageMaker usage types above
  AWSComputeSavingsPlan           Compute Savings Plans rates for the EC2 BoxUsage types above
The EC2 CSV is several GB; it is streamed and filtered line by line. No credentials needed.
Status: [TESTED-OFFLINE] (filters tested on fixture rows); the download ran on 2026-12-10.
"""
import csv
import datetime as dt
import io
import json
import pathlib
import re
import sys
import urllib.request

PL = "https://pricing.us-east-1.amazonaws.com"
INSTANCES = ["ml.c7i.xlarge", "ml.m7i.xlarge", "ml.g4dn.xlarge", "ml.g5.xlarge", "ml.g6.xlarge", "ml.g6.2xlarge",
             "ml.g6.4xlarge", "ml.g6.12xlarge", "ml.g6e.xlarge", "ml.g6e.2xlarge", "ml.inf2.xlarge", "ml.inf2.8xlarge"]
EC2_INSTANCES = ["g6.xlarge", "g6.2xlarge", "g6.12xlarge", "g6e.xlarge", "g5.xlarge", "inf2.xlarge", "inf2.8xlarge",
                 "m7i.xlarge", "c7i.xlarge"]
SM_RE = re.compile(r"^USE1-(Host|AsyncInf|Tsform):(" + "|".join(re.escape(i) for i in INSTANCES) + r")$"
                   r"|^USE1-ServerlessInf:Mem-\dGB$|^USE1-ProvisionedConcurrency:(Mem|Usage)-\dGB$|^USE1-Hst:Data-Bytes-(In|Out)$")
EC2_RE = re.compile(r"^BoxUsage:(" + "|".join(re.escape(i) for i in EC2_INSTANCES) + r")$")


def _meta_and_reader(lines_iter):
    meta = {}
    for _ in range(5):
        parts = next(csv.reader([next(lines_iter)]))
        if len(parts) == 2:
            meta[parts[0]] = parts[1]
    return meta, csv.DictReader(lines_iter)


def sm_rows(lines_iter):
    meta, rd = _meta_and_reader(lines_iter)
    out = []
    for r in rd:
        if r["TermType"] == "OnDemand" and SM_RE.search(r["usageType"]):
            out.append({"usagetype": r["usageType"], "unit": r["Unit"], "usd_per_unit": float(r["PricePerUnit"]),
                        "instance_type": r.get("Instance Type") or None, "description": r["PriceDescription"],
                        "begin_range": r["StartingRange"] or "0", "end_range": r["EndingRange"] or "Inf", "model": None})
    return meta, out


def ec2_rows(lines_iter):
    meta, rd = _meta_and_reader(lines_iter)
    out = []
    for r in rd:
        if (r["TermType"] == "OnDemand" and EC2_RE.search(r["usageType"]) and r["Operating System"] == "Linux"
                and r["Tenancy"] == "Shared" and r["License Model"] == "No License required"
                and r["Pre Installed S/W"] == "NA" and r["CapacityStatus"] == "Used"):
            out.append({"usagetype": r["usageType"], "unit": r["Unit"], "usd_per_unit": float(r["PricePerUnit"]),
                        "instance_type": r["Instance Type"], "gpu": r.get("GPU") or None, "vcpu": r["vCPU"],
                        "memory": r["Memory"], "description": r["PriceDescription"], "begin_range": "0",
                        "end_range": "Inf", "model": None})
    return meta, out


def sp_rates(doc, usage_types, ec2=False):
    plans = {}
    for t in doc["terms"]["savingsPlan"]:
        name = t["description"]
        for r in t["rates"]:
            ut = r["discountedUsageType"]
            key = ut[5:] if ut.startswith("USE1-") else ut
            if ec2:
                if r.get("discountedOperation") != "RunInstances" or key not in usage_types:
                    continue
            elif ut not in usage_types:
                continue
            plans.setdefault(name, {})[key if ec2 else ut] = float(r["discountedRate"]["price"])
    return plans


def _lines(url):
    resp = urllib.request.urlopen(url, timeout=600)
    return (ln.decode("utf-8").rstrip("\r\n") for ln in resp)


def main(out_path):
    snap = {"region": "us-east-1", "retrieved_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "currency": "USD", "note": "see ch31-sagemaker-inference/snapshot_batch5.py for filters", "offers": {},
            "savings_plans": {}}
    url = f"{PL}/offers/v1.0/aws/AmazonSageMaker/current/us-east-1/index.csv"
    meta, rows = sm_rows(_lines(url))
    snap["offers"]["AmazonSageMaker"] = {"version": meta.get("Version"), "source": url, "rows": rows}
    url = f"{PL}/offers/v1.0/aws/AmazonEC2/current/us-east-1/index.csv"
    meta, erows = ec2_rows(_lines(url))
    snap["offers"]["AmazonEC2"] = {"version": meta.get("Version"), "source": url, "rows": erows}
    for offer, uts, ec2 in (("AWSMachineLearningSavingsPlans", {r["usagetype"] for r in rows}, False),
                            ("AWSComputeSavingsPlan", {r["usagetype"] for r in erows}, True)):
        idx = json.loads(urllib.request.urlopen(f"{PL}/savingsPlan/v1.0/aws/{offer}/current/region_index.json").read())
        vurl = PL + next(r["versionUrl"] for r in idx["regions"] if r["regionCode"] == "us-east-1")
        doc = json.loads(urllib.request.urlopen(vurl, timeout=600).read())
        snap["savings_plans"][offer] = {"version": doc["version"], "source": vurl, "plans": sp_rates(doc, uts, ec2)}
    for k, v in snap["offers"].items():
        print(k, v["version"], len(v["rows"]))
    for k, v in snap["savings_plans"].items():
        print(k, v["version"], {p: len(r) for p, r in v["plans"].items()})
    pathlib.Path(out_path).write_text(json.dumps(snap, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(pathlib.Path(__file__).resolve().parent.parent
                                                      / "common/pricing/batch5-us-east-1-2026-12-10.json"))
