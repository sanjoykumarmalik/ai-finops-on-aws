#!/usr/bin/env python3
"""Lab 32.1: a multi-model endpoint (MME) for per-tenant GL models, and the inference-component (IC) spec
used for the named tenants. Chapter 32.

deploy_mme()  create_model (Mode MultiModel, ModelDataUrl = S3 *prefix* holding one tar.gz per tenant),
              create_endpoint_config (real-time, 2 instances, VPC), create_endpoint; all tagged.
invoke()      invoke_endpoint with TargetModel = "<tenant>.tar.gz"; the caller logs tenant and invocation
              for Query 32.1 because CUR has no per-model cost.
ic_spec()     the create_inference_component request for a named tenant (reserved cores, memory, copies).
teardown()    deletes endpoint, config and model.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
TAGS = [{"Key": "app", "Value": "companyasaasprod"}, {"Key": "feature", "Value": "gl-coding"},
        {"Key": "model", "Value": "gl-per-tenant"}]


def deploy_mme(sm, *, name, image, s3_prefix, role_arn, subnets, security_groups,
               instance="ml.m7i.xlarge", count=2):
    if not s3_prefix.endswith("/"):
        raise ValueError("MME ModelDataUrl must be an S3 prefix ending in '/'")
    sm.create_model(ModelName=name, ExecutionRoleArn=role_arn, Tags=TAGS,
                    PrimaryContainer={"Image": image, "Mode": "MultiModel", "ModelDataUrl": s3_prefix},
                    VpcConfig={"Subnets": subnets, "SecurityGroupIds": security_groups})
    sm.create_endpoint_config(EndpointConfigName=name, Tags=TAGS, ProductionVariants=[
        {"VariantName": "AllTraffic", "ModelName": name, "InstanceType": instance, "InitialInstanceCount": count}])
    return sm.create_endpoint(EndpointName=name, EndpointConfigName=name, Tags=TAGS)["EndpointArn"]


def invoke(runtime, endpoint, tenant_id, body):
    r = runtime.invoke_endpoint(EndpointName=endpoint, TargetModel=f"{tenant_id}.tar.gz",
                                ContentType="application/json", Body=body)
    return r["Body"].read(), {"endpoint": endpoint, "tenant_id": tenant_id, "invocations": 1}


def ic_spec(endpoint, tenant_id, model_name, cores=1.0, memory_mb=1024, copies=1):
    return {"InferenceComponentName": f"gl-{tenant_id}", "EndpointName": endpoint, "VariantName": "AllTraffic",
            "Specification": {"ModelName": model_name, "ComputeResourceRequirements": {
                "NumberOfCpuCoresRequired": cores, "MinMemoryRequiredInMb": memory_mb}},
            "RuntimeConfig": {"CopyCount": copies},
            "Tags": TAGS + [{"Key": "tenant", "Value": tenant_id}]}


def teardown(sm, name):
    sm.delete_endpoint(EndpointName=name)
    sm.delete_endpoint_config(EndpointConfigName=name)
    sm.delete_model(ModelName=name)
