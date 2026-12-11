#!/usr/bin/env python3
"""Deploy the GL classifier as a SageMaker AI serverless endpoint, tagged for cost allocation. Chapter 31.

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] live.
Usage: python3 deploy_serverless.py --model-data s3://BUCKET/gl/model.tar.gz --image IMAGE_URI --role ROLE_ARN
"""
import argparse

import boto3

TAGS = [{"Key": "app", "Value": "companyasaasprod"}, {"Key": "feature", "Value": "extraction"},
        {"Key": "model", "Value": "gl-classifier"}]


def deploy(sm, *, name, image, model_data, role_arn, memory_mb=2048, max_concurrency=5, provisioned=0):
    if memory_mb not in (1024, 2048, 3072, 4096, 5120, 6144):
        raise ValueError("memory must be 1024 to 6144 MB in 1 GB steps")
    if provisioned > max_concurrency:
        raise ValueError("provisioned concurrency must not exceed max concurrency")
    sm.create_model(ModelName=name, ExecutionRoleArn=role_arn,
                    PrimaryContainer={"Image": image, "ModelDataUrl": model_data}, Tags=TAGS)
    cfg = {"MemorySizeInMB": memory_mb, "MaxConcurrency": max_concurrency}
    if provisioned:
        cfg["ProvisionedConcurrency"] = provisioned
    sm.create_endpoint_config(EndpointConfigName=name, Tags=TAGS,
                              ProductionVariants=[{"VariantName": "AllTraffic", "ModelName": name,
                                                   "ServerlessConfig": cfg}])
    return sm.create_endpoint(EndpointName=name, EndpointConfigName=name, Tags=TAGS)["EndpointArn"]


def teardown(sm, name):
    sm.delete_endpoint(EndpointName=name)
    sm.delete_endpoint_config(EndpointConfigName=name)
    sm.delete_model(ModelName=name)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="companyasaasprod-gl-serverless")
    ap.add_argument("--model-data", required=True)
    ap.add_argument("--image", required=True)
    ap.add_argument("--role", required=True)
    ap.add_argument("--delete", action="store_true")
    a = ap.parse_args(argv)
    sm = boto3.client("sagemaker", region_name="us-east-1")
    if a.delete:
        teardown(sm, a.name)
    else:
        print(deploy(sm, name=a.name, image=a.image, model_data=a.model_data, role_arn=a.role))


if __name__ == "__main__":
    main()
