#!/usr/bin/env python3
"""Cost of finished SageMaker training jobs, from DescribeTrainingJob. Chapter 20, Lab 20.1.

  compute   = BillableTimeInSeconds / 3600 x InstanceCount x on-demand price      (Formula 20.1)
  warm pool = WarmPoolStatus.ResourceRetainedBillableTimeInSeconds / 3600 x count x price
  spot saving % = (1 - BillableTimeInSeconds / TrainingTimeInSeconds) x 100      (Formula 20.2)

For Managed Spot Training, SageMaker reports BillableTimeInSeconds already reduced by the
spot discount, so Formula 20.1 at the on-demand rate gives the spot cost. This is how the
SageMaker console computes "Managed spot training savings". Storage volumes (VolumeSizeInGB) and
S3 are billed separately and not included. Jobs that report BillableTokenCount are billed by token,
not by instance time: they are listed with cost None.

Prices [MEASURED]: AmazonSageMaker offer in common/pricing/batch3-us-east-1-2026-12-10.json.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against a live account.
"""
import argparse
import json
import pathlib
import sys

import boto3

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "common"))
from tiered_prices import Tiers  # noqa: E402


def price(t, instance_type, family="Train"):
    return t.unit("AmazonSageMaker", f"USE1-{family}:{instance_type}")


def job_cost(desc, t):
    rc = desc["ResourceConfig"]
    itype, n = rc.get("InstanceType"), rc.get("InstanceCount", 1)
    billable, training = desc.get("BillableTimeInSeconds"), desc.get("TrainingTimeInSeconds")
    row = {"job": desc["TrainingJobName"], "status": desc["TrainingJobStatus"], "instance": itype, "count": n,
           "spot": desc.get("EnableManagedSpotTraining", False), "training_s": training, "billable_s": billable,
           "checkpointed": "CheckpointConfig" in desc, "compute_usd": None, "warm_pool_usd": 0.0,
           "spot_saving_pct": None, "billable_tokens": desc.get("BillableTokenCount")}
    if row["billable_tokens"] is not None or billable is None or itype is None:
        return row
    p = price(t, itype)
    row["compute_usd"] = billable / 3600 * n * p
    wp = desc.get("WarmPoolStatus", {}).get("ResourceRetainedBillableTimeInSeconds")
    if wp:
        row["warm_pool_usd"] = wp / 3600 * n * p
    if row["spot"] and training:
        row["spot_saving_pct"] = (1 - billable / training) * 100
    return row


def list_jobs(sm, name_contains, max_jobs=50):
    out, kw = [], {"NameContains": name_contains, "MaxResults": 50, "StatusEquals": "Completed"}
    while len(out) < max_jobs:
        r = sm.list_training_jobs(**kw)
        out += [j["TrainingJobName"] for j in r["TrainingJobSummaries"]]
        if "NextToken" not in r:
            break
        kw["NextToken"] = r["NextToken"]
    return out[:max_jobs]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--name-contains", default="companyasaasprod-gl")
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args(argv)
    sm, t = boto3.client("sagemaker", region_name=a.region), Tiers()
    total = 0.0
    for name in list_jobs(sm, a.name_contains):
        row = job_cost(sm.describe_training_job(TrainingJobName=name), t)
        total += (row["compute_usd"] or 0) + row["warm_pool_usd"]
        print(json.dumps(row, default=str))
    print(f"total USD {total:,.2f} (instance time only; SageMaker offer {t.version('AmazonSageMaker')})")


if __name__ == "__main__":
    sys.exit(main())
