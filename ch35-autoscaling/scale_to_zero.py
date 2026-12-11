#!/usr/bin/env python3
"""Lab 35.1: let a SageMaker AI inference component scale to zero, as documented:
  1. register the copy count as a scalable target with min-capacity 0
  2. target tracking on SageMakerInferenceComponentInvocationsPerCopy for scale-in
  3. a step scaling policy for scale-out from zero
  4. a CloudWatch alarm on NoCapacityInvocationFailures (Sum, 60 s) that runs the step policy
The endpoint config must set ManagedInstanceScaling MinInstanceCount 0. The first request at zero fails;
callers must retry or queue (Section 35.4).
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import argparse

import boto3

DIM = "sagemaker:inference-component:DesiredCopyCount"


def enable(aas, cw, ic_name, max_copies=2, scale_in_cooldown=900):
    rid = f"inference-component/{ic_name}"
    aas.register_scalable_target(ServiceNamespace="sagemaker", ResourceId=rid, ScalableDimension=DIM,
                                 MinCapacity=0, MaxCapacity=max_copies)
    aas.put_scaling_policy(PolicyName=f"{ic_name}-track", ServiceNamespace="sagemaker", ResourceId=rid,
                           ScalableDimension=DIM, PolicyType="TargetTrackingScaling",
                           TargetTrackingScalingPolicyConfiguration={
                               "PredefinedMetricSpecification": {
                                   "PredefinedMetricType": "SageMakerInferenceComponentInvocationsPerCopy"},
                               "TargetValue": 1, "ScaleInCooldown": scale_in_cooldown, "ScaleOutCooldown": 300})
    step = aas.put_scaling_policy(PolicyName=f"{ic_name}-from-zero", ServiceNamespace="sagemaker", ResourceId=rid,
                                  ScalableDimension=DIM, PolicyType="StepScaling",
                                  StepScalingPolicyConfiguration={
                                      "AdjustmentType": "ChangeInCapacity", "MetricAggregationType": "Maximum",
                                      "Cooldown": 60,
                                      "StepAdjustments": [{"MetricIntervalLowerBound": 0, "ScalingAdjustment": 1}]})
    # The guide's example uses GreaterThanThreshold 1, which waits for a second failure in the minute.
    # We wake on the first one.
    cw.put_metric_alarm(AlarmName=f"{ic_name}-no-capacity", AlarmActions=[step["PolicyARN"]],
                        Namespace="AWS/SageMaker", MetricName="NoCapacityInvocationFailures",
                        Dimensions=[{"Name": "InferenceComponentName", "Value": ic_name}],
                        Statistic="Sum", Period=60, EvaluationPeriods=1, DatapointsToAlarm=1,
                        Threshold=1, ComparisonOperator="GreaterThanOrEqualToThreshold",
                        TreatMissingData="notBreaching")
    return step["PolicyARN"]


def disable(aas, cw, ic_name):
    rid = f"inference-component/{ic_name}"
    cw.delete_alarms(AlarmNames=[f"{ic_name}-no-capacity"])
    for name in (f"{ic_name}-track", f"{ic_name}-from-zero"):
        aas.delete_scaling_policy(PolicyName=name, ServiceNamespace="sagemaker", ResourceId=rid, ScalableDimension=DIM)
    aas.deregister_scalable_target(ServiceNamespace="sagemaker", ResourceId=rid, ScalableDimension=DIM)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ic", required=True)
    ap.add_argument("--delete", action="store_true")
    a = ap.parse_args()
    aas = boto3.client("application-autoscaling", region_name="us-east-1")
    cw = boto3.client("cloudwatch", region_name="us-east-1")
    print(disable(aas, cw, a.ic) if a.delete else enable(aas, cw, a.ic))
