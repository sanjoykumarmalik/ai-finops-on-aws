#!/usr/bin/env python3
"""Lab 44.1: measure the month's allocation drivers per feature and write them for Query 44.1.

The AI gateway writes one JSON log line per request with feature, tenant_id, request_bytes and response_bytes
(Chapter 11). Logs Insights sums them per feature. Log bytes per feature come from the invocation-log
ledger (Chapter 12); GPU requested hours from split cost allocation data (Chapter 13); evaluation cost from
the feature=evaluation tag with the evaluated feature in requestMetadata (Chapter 43).
The output CSV (period, driver, feature, amount) is the drivers table that Query 44.1 joins to the pool.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import csv
import io
import time

GATEWAY_QUERY = """fields feature, request_bytes, response_bytes
| stats count(*) as requests, sum(request_bytes + response_bytes) / 1e9 as gb by feature"""


def gateway_drivers(logs, group, start, end, sleep=time.sleep):
    qid = logs.start_query(logGroupName=group, startTime=int(start), endTime=int(end),
                           queryString=GATEWAY_QUERY)["queryId"]
    while True:
        r = logs.get_query_results(queryId=qid)
        if r["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
            break
        sleep(5)
    if r["status"] != "Complete":
        raise RuntimeError(f"Logs Insights query {r['status']}")
    out = {"gateway_requests": {}, "gateway_gb": {}}
    for row in r["results"]:
        f = {x["field"]: x["value"] for x in row}
        out["gateway_requests"][f["feature"]] = float(f["requests"])
        out["gateway_gb"][f["feature"]] = float(f["gb"])
    return out


def to_csv(period, drivers):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["period", "driver", "feature", "amount"])
    for d, per in sorted(drivers.items()):
        for f, v in sorted(per.items()):
            w.writerow([period, d, f, v])
    return buf.getvalue()


def upload(s3, bucket, period, drivers):
    key = f"allocation-drivers/period={period}/drivers.csv"
    s3.put_object(Bucket=bucket, Key=key, Body=to_csv(period, drivers).encode(), ServerSideEncryption="aws:kms")
    return key
