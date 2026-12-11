#!/usr/bin/env python3
"""Find EC2 Capacity Block and SageMaker training-plan offerings and turn each into an
effective hourly rate per instance, so it can be fed to capacity_risk.py. Chapter 21, Lab 21.1.

  effective rate = UpfrontFee / (duration hours x instance count)                 (Formula 21.4)

Read-only by default. `--dry-run-purchase OFFERING_ID` calls PurchaseCapacityBlock with
DryRun=True, which checks permissions and buys nothing. A real purchase is not offered here:
Capacity Blocks and training plans are paid up front and cannot be cancelled.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against a live account.
"""
import argparse
import datetime as dt
import json
import sys

import boto3
from botocore.exceptions import ClientError


def block_offerings(ec2, instance_type, count, days, start, end):
    r = ec2.describe_capacity_block_offerings(InstanceType=instance_type, InstanceCount=count,
                                              CapacityDurationHours=days * 24,
                                              StartDateRange=start, EndDateRange=end)
    out = []
    for o in r.get("CapacityBlockOfferings", []):
        hours = o["CapacityBlockDurationHours"]
        fee = float(o["UpfrontFee"])
        out.append({"source": "ec2-capacity-block", "id": o["CapacityBlockOfferingId"], "az": o["AvailabilityZone"],
                    "start": str(o["StartDate"]), "end": str(o["EndDate"]), "hours": hours,
                    "count": o["InstanceCount"], "upfront_usd": fee,
                    "effective_rate": fee / (hours * o["InstanceCount"])})
    return sorted(out, key=lambda x: (x["effective_rate"], x["start"]))


def plan_offerings(sm, instance_type, count, days, start, end, target="training-job"):
    r = sm.search_training_plan_offerings(InstanceType=instance_type, InstanceCount=count,
                                          StartTimeAfter=start, EndTimeBefore=end,
                                          DurationHours=days * 24, TargetResources=[target])
    out = []
    for o in r.get("TrainingPlanOfferings", []):
        fee = float(o["UpfrontFee"])
        hours = o["DurationHours"] + o.get("DurationMinutes", 0) / 60
        n = sum(c["InstanceCount"] for c in o.get("ReservedCapacityOfferings", [])) or count
        out.append({"source": f"sagemaker-plan:{target}", "id": o["TrainingPlanOfferingId"], "hours": hours,
                    "count": n, "upfront_usd": fee, "effective_rate": fee / (hours * n)})
    return sorted(out, key=lambda x: x["effective_rate"])


def dry_run_purchase(ec2, offering_id):
    try:
        ec2.purchase_capacity_block(CapacityBlockOfferingId=offering_id, InstancePlatform="Linux/UNIX", DryRun=True)
    except ClientError as e:
        code = e.response["Error"]["Code"]
        return "permitted (DryRunOperation)" if code == "DryRunOperation" else f"denied: {code}"
    return "unexpected: call succeeded"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-type", default="p5.48xlarge")
    ap.add_argument("--count", type=int, default=8)
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--weeks-ahead", type=int, default=8)
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--dry-run-purchase")
    a = ap.parse_args(argv)
    now = dt.datetime.now(dt.timezone.utc)
    end = now + dt.timedelta(weeks=a.weeks_ahead)
    ec2 = boto3.client("ec2", region_name=a.region)
    sm = boto3.client("sagemaker", region_name=a.region)
    if a.dry_run_purchase:
        print(dry_run_purchase(ec2, a.dry_run_purchase))
        return
    rows = block_offerings(ec2, a.instance_type, a.count, a.days, now, end)
    rows += plan_offerings(sm, "ml." + a.instance_type, a.count, a.days, now, end)
    for r in rows:
        print(json.dumps(r))


if __name__ == "__main__":
    sys.exit(main())
