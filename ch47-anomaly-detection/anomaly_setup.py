#!/usr/bin/env python3
"""Lab 47.1: the hour-class and day-class detectors for CompanyASaaSProd's AI account.

token_alarm()        CloudWatch anomaly-detection alarm on AWS/Bedrock OutputTokenCount (or InputTokenCount)
                     for one model id, 5-minute periods, 3 of 3 breaching, upper band only, to an SNS topic
cad_monitor()        Cost Anomaly Detection: one dimensional monitor by AWS service, and an IMMEDIATE
                     subscription for anomalies with total impact of at least USD 100 to the same topic
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""


def token_alarm(cw, model_id, topic_arn, metric="OutputTokenCount", band=3):
    name = f"bedrock-{metric}-{model_id.replace(':', '-')}-anomaly"
    cw.put_metric_alarm(
        AlarmName=name, AlarmDescription=f"Chapter 47 hour-class detector for {model_id}",
        ActionsEnabled=True, AlarmActions=[topic_arn], ComparisonOperator="GreaterThanUpperThreshold",
        EvaluationPeriods=3, DatapointsToAlarm=3, ThresholdMetricId="band", TreatMissingData="notBreaching",
        Metrics=[{"Id": "tokens", "ReturnData": True,
                  "MetricStat": {"Metric": {"Namespace": "AWS/Bedrock", "MetricName": metric,
                                            "Dimensions": [{"Name": "ModelId", "Value": model_id}]},
                                 "Period": 300, "Stat": "Sum"}},
                 {"Id": "band", "Expression": f"ANOMALY_DETECTION_BAND(tokens, {band})", "Label": "expected",
                  "ReturnData": True}],
        Tags=[{"Key": "feature", "Value": "finops"}])
    return name


def cad_monitor(ce, topic_arn, min_impact_usd=100):
    mon = ce.create_anomaly_monitor(AnomalyMonitor={"MonitorName": "companyasaasprod-ai-services",
                                                    "MonitorType": "DIMENSIONAL", "MonitorDimension": "SERVICE"})
    sub = ce.create_anomaly_subscription(AnomalySubscription={
        "SubscriptionName": "companyasaasprod-ai-immediate", "MonitorArnList": [mon["MonitorArn"]],
        "Subscribers": [{"Type": "SNS", "Address": topic_arn}], "Frequency": "IMMEDIATE",
        "ThresholdExpression": {"Dimensions": {"Key": "ANOMALY_TOTAL_IMPACT_ABSOLUTE",
                                               "Values": [str(min_impact_usd)],
                                               "MatchOptions": ["GREATER_THAN_OR_EQUAL"]}}})
    return mon["MonitorArn"], sub["SubscriptionArn"]
