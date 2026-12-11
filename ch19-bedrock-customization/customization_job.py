#!/usr/bin/env python3
"""Start, watch, deploy and retire a Nova fine-tuning job on Amazon Bedrock. Chapter 19, Lab 19.1.

  start   CreateModelCustomizationJob (FINE_TUNING) with cost-allocation tags on the job and
          the custom model, and a hard cap on what this run may cost (checked before submission)
  status  GetModelCustomizationJob
  deploy  CreateCustomModelDeployment (on-demand; bill = tokens at the base model's rate)
  retire  DeleteCustomModelDeployment and DeleteCustomModel (storage stops at deletion)

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against the live service.
The base-model identifier for Nova Lite customization is amazon.nova-lite-v1:0:300k; confirm
it with `aws bedrock list-foundation-models --by-customization-type FINE_TUNING`.
"""
import argparse
import json
import sys
import uuid

import boto3

BASE = "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-lite-v1:0:300k"


def tags(feature, model_version, cost_center="companyasaasprod-ml"):
    return [{"key": "app", "value": "companyasaasprod"}, {"key": "feature", "value": feature},
            {"key": "model_version", "value": model_version}, {"key": "cost_center", "value": cost_center}]


def start(br, *, name, role_arn, train_uri, val_uri, out_uri, model_version, est_usd, max_usd,
          epochs=2, learning_rate="0.00001", warmup=10, base=BASE, token=None):
    if est_usd > max_usd:
        raise SystemExit(f"estimated training cost USD {est_usd:,.2f} exceeds cap USD {max_usd:,.2f}")
    t = tags("extraction", model_version)
    return br.create_model_customization_job(
        jobName=name, customModelName=f"companyasaasprod-extract-{model_version}", roleArn=role_arn,
        baseModelIdentifier=base, customizationType="FINE_TUNING",
        hyperParameters={"epochCount": str(epochs), "learningRate": learning_rate,
                         "learningRateWarmupSteps": str(warmup)},
        trainingDataConfig={"s3Uri": train_uri}, validationDataConfig={"validators": [{"s3Uri": val_uri}]},
        outputDataConfig={"s3Uri": out_uri}, jobTags=t, customModelTags=t,
        clientRequestToken=token or str(uuid.uuid4()))["jobArn"]


def status(br, job_arn):
    r = br.get_model_customization_job(jobIdentifier=job_arn)
    return {"status": r["status"], "outputModelArn": r.get("outputModelArn"),
            "trainingMetrics": r.get("trainingMetrics"), "validationMetrics": r.get("validationMetrics")}


def deploy(br, model_arn, model_version, token=None):
    return br.create_custom_model_deployment(
        modelDeploymentName=f"companyasaasprod-extract-{model_version}", modelArn=model_arn,
        description="CompanyASaaSProd extraction, on-demand", tags=tags("extraction", model_version),
        clientRequestToken=token or str(uuid.uuid4()))["customModelDeploymentArn"]


def retire(br, deployment_arn, model_arn):
    br.delete_custom_model_deployment(customModelDeploymentIdentifier=deployment_arn)
    br.delete_custom_model(modelIdentifier=model_arn)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    for k in ("name", "role-arn", "train-uri", "val-uri", "out-uri", "model-version"):
        s.add_argument(f"--{k}", required=True)
    s.add_argument("--est-usd", type=float, required=True)
    s.add_argument("--max-usd", type=float, default=1000.0)
    sub.add_parser("status").add_argument("job_arn")
    d = sub.add_parser("deploy")
    d.add_argument("model_arn")
    d.add_argument("--model-version", required=True)
    r = sub.add_parser("retire")
    r.add_argument("deployment_arn")
    r.add_argument("model_arn")
    a = ap.parse_args(argv)
    br = boto3.client("bedrock", region_name="us-east-1")
    if a.cmd == "start":
        print(start(br, name=a.name, role_arn=a.role_arn, train_uri=a.train_uri, val_uri=a.val_uri,
                    out_uri=a.out_uri, model_version=a.model_version, est_usd=a.est_usd, max_usd=a.max_usd))
    elif a.cmd == "status":
        print(json.dumps(status(br, a.job_arn), default=str))
    elif a.cmd == "deploy":
        print(deploy(br, a.model_arn, a.model_version))
    else:
        retire(br, a.deployment_arn, a.model_arn)
        print("deleted")


if __name__ == "__main__":
    sys.exit(main())
