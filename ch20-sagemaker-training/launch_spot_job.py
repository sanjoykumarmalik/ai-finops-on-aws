#!/usr/bin/env python3
"""Launch CompanyASaaSProd's GL-coding retrain as a Managed Spot Training job with checkpoints.
Chapter 20, Lab 20.1. Uses the SageMaker built-in XGBoost algorithm (multi:softmax), so no
container build is needed.

Cost controls in the request:
  EnableManagedSpotTraining   bill at spot rates
  MaxRuntimeInSeconds         cap on billed training time
  MaxWaitTimeInSeconds        cap on wall-clock time including waiting for spot (>= MaxRuntime)
  CheckpointConfig            resume after an interruption instead of starting over
  Tags                        model_version and feature for Query 20.1 and Chapter 23

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against a live account.
Confirm the image URI for your Region: SageMaker Developer Guide, "Docker Registry Paths and
Example Code" (XGBoost, us-east-1 account 683313688378).
"""
import argparse
import sys

import boto3

IMAGE = "683313688378.dkr.ecr.us-east-1.amazonaws.com/sagemaker-xgboost:1.7-1"


def request(name, role_arn, bucket, model_version, instance="ml.m5.xlarge", max_runtime=3600, max_wait=7200,
            spot=True):
    if spot and max_wait < max_runtime:
        raise ValueError("MaxWaitTimeInSeconds must be >= MaxRuntimeInSeconds")
    base = f"s3://{bucket}/gl-coding"
    req = {
        "TrainingJobName": name,
        "AlgorithmSpecification": {"TrainingImage": IMAGE, "TrainingInputMode": "File"},
        "RoleArn": role_arn,
        "HyperParameters": {"objective": "multi:softmax", "num_class": "12", "num_round": "200",
                            "max_depth": "6", "eta": "0.2", "eval_metric": "merror"},
        "InputDataConfig": [
            {"ChannelName": ch, "ContentType": "text/csv",
             "DataSource": {"S3DataSource": {"S3DataType": "S3Prefix", "S3Uri": f"{base}/data/{ch}/",
                                             "S3DataDistributionType": "FullyReplicated"}}}
            for ch in ("train", "validation")],
        "OutputDataConfig": {"S3OutputPath": f"{base}/output/"},
        "ResourceConfig": {"InstanceType": instance, "InstanceCount": 1, "VolumeSizeInGB": 10},
        "StoppingCondition": {"MaxRuntimeInSeconds": max_runtime},
        "Tags": [{"Key": "app", "Value": "companyasaasprod"}, {"Key": "feature", "Value": "gl-coding"},
                 {"Key": "model_version", "Value": model_version}],
    }
    if spot:
        req["EnableManagedSpotTraining"] = True
        req["StoppingCondition"]["MaxWaitTimeInSeconds"] = max_wait
        req["CheckpointConfig"] = {"S3Uri": f"{base}/checkpoints/{model_version}/"}
    return req


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--role-arn", required=True)
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--model-version", required=True)
    ap.add_argument("--on-demand", action="store_true")
    a = ap.parse_args(argv)
    sm = boto3.client("sagemaker", region_name="us-east-1")
    r = sm.create_training_job(**request(a.name, a.role_arn, a.bucket, a.model_version, spot=not a.on_demand))
    print(r["TrainingJobArn"])


if __name__ == "__main__":
    sys.exit(main())
