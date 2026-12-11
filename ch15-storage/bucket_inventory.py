#!/usr/bin/env python3
"""Size, object count, average object size and storage cost per storage class for
S3 buckets, from the free daily S3 storage metrics in CloudWatch. Chapter 15, Lab 15.1.

Flags buckets whose average object is below 128 KB: lifecycle transitions and
Intelligent-Tiering monitoring are charged per object, so for small objects they
can cost more than they save (Section 15.3).
Status: [TESTED-OFFLINE] with botocore Stubber; live [UNTESTED].
Cost: CloudWatch GetMetricData USD 0.01 per 1,000 metrics requested.
"""
import argparse
import datetime as dt

import boto3

import lifecycle_cost as lc

STORAGE_TYPES = {  # CloudWatch StorageType dimension -> rate key in lifecycle_cost.RATE
    "StandardStorage": "STANDARD", "StandardIAStorage": "STANDARD_IA",
    "GlacierInstantRetrievalStorage": "GLACIER_IR", "DeepArchiveStorage": "DEEP_ARCHIVE",
    "IntelligentTieringFAStorage": "IT_FREQUENT", "IntelligentTieringIAStorage": "IT_INFREQUENT",
    "IntelligentTieringAIAStorage": "IT_ARCHIVE_INSTANT",
}


def inventory(cw, bucket, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    queries = [{"Id": f"s{i}", "MetricStat": {"Metric": {"Namespace": "AWS/S3", "MetricName": "BucketSizeBytes",
                "Dimensions": [{"Name": "BucketName", "Value": bucket}, {"Name": "StorageType", "Value": st}]},
                "Period": 86400, "Stat": "Average"}, "Label": st} for i, st in enumerate(STORAGE_TYPES)]
    queries.append({"Id": "objects", "MetricStat": {"Metric": {"Namespace": "AWS/S3", "MetricName": "NumberOfObjects",
                    "Dimensions": [{"Name": "BucketName", "Value": bucket},
                                   {"Name": "StorageType", "Value": "AllStorageTypes"}]},
                    "Period": 86400, "Stat": "Average"}, "Label": "objects"})
    r = cw.get_metric_data(MetricDataQueries=queries, StartTime=now - dt.timedelta(days=3), EndTime=now)
    latest = {m["Label"]: (m["Values"][0] if m["Values"] else 0.0) for m in r["MetricDataResults"]}
    rows, total_bytes = [], 0.0
    for st, key in STORAGE_TYPES.items():
        b = latest.get(st, 0.0)
        if b:
            gb = b / 1024 ** 3
            rows.append({"storage_type": st, "gb": gb, "usd_month": gb * lc.RATE[key]})
            total_bytes += b
    objects = latest.get("objects", 0.0)
    avg_kb = total_bytes / objects / 1024 if objects else 0.0
    return {"bucket": bucket, "objects": objects, "avg_object_kb": avg_kb, "small_objects_warning": 0 < avg_kb < 128,
            "classes": rows, "usd_month": sum(x["usd_month"] for x in rows)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("buckets", nargs="+")
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args()
    cw = boto3.client("cloudwatch", region_name=a.region)
    for b in a.buckets:
        inv = inventory(cw, b)
        print(f"{b}: {inv['objects']:,.0f} objects, avg {inv['avg_object_kb']:,.0f} KB, "
              f"~USD {inv['usd_month']:,.2f}/month storage" + ("  [avg < 128 KB: check per-object fees]" if inv["small_objects_warning"] else ""))
        for c in inv["classes"]:
            print(f"   {c['storage_type']:34s}{c['gb']:12,.1f} GB   USD {c['usd_month']:10,.2f}")


if __name__ == "__main__":
    main()
