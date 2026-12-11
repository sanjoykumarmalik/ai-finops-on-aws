import math
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import min_capacity as mc
import scale_to_zero as stz
import sqltest
from tiered_prices import BATCH5, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH5)


def test_erlang_c_known_values():
    assert mc.erlang_c(1, 0.5) == pytest.approx(0.5)            # M/M/1: P(wait) = rho
    assert mc.erlang_c(2, 1.0) == pytest.approx(1 / 3)
    assert mc.servers_for_slo(lam=30, mu=24, slo_s=0.3) >= 2


def test_queueing_floor_is_one_gpu():
    assert mc.queueing_floor("reranker") == 1 and mc.queueing_floor("doc-layout") == 1


def test_policies_by_hand():
    p = mc.policies(T)
    assert p["business_hours"] + p["off_hours"] == 730
    assert p["P1 2 nodes always"]["usd"] == pytest.approx(2 * 730 * 0.9776)
    assert p["P2 2 nodes business hours, 1 off-hours"]["usd"] == pytest.approx((2 * p["business_hours"] + p["off_hours"]) * 0.9776)
    assert p["P3 2 nodes business hours, 0 off-hours"]["zero_share"] < 1e-6      # never idle 15 minutes off-hours
    assert p["P2 2 nodes business hours, 1 off-hours"]["missed_slo_per_month"] < 1


def test_formula_35_2():
    r = mc.sparse_ic(T, 2)
    assert r["zero_share"] == pytest.approx(math.exp(-0.5))
    assert r["wakes"] == pytest.approx(730 * 2 * math.exp(-0.5))
    assert r["failed_requests"] / r["requests"] > 0.7
    assert mc.sparse_ic(T, 60)["scale_to_zero_usd"] == pytest.approx(730 * 1.1267, rel=1e-6)


def test_scale_to_zero_lab_stubbed():
    aas = boto3.client("application-autoscaling", region_name="us-east-1")
    cw = boto3.client("cloudwatch", region_name="us-east-1")
    arn = "arn:aws:autoscaling:us-east-1:111122223333:scalingPolicy:1:resource/sagemaker/inference-component/x:policyName/x-from-zero"
    with Stubber(aas) as sa, Stubber(cw) as sc:
        sa.add_response("register_scalable_target", {}, {"ServiceNamespace": "sagemaker", "ResourceId": "inference-component/x",
                                                         "ScalableDimension": stz.DIM, "MinCapacity": 0, "MaxCapacity": 2})
        sa.add_response("put_scaling_policy", {"PolicyARN": arn.replace("from-zero", "track")}, ANY_POLICY("TargetTrackingScaling"))
        sa.add_response("put_scaling_policy", {"PolicyARN": arn}, ANY_POLICY("StepScaling"))
        sc.add_response("put_metric_alarm", {}, {"AlarmName": "x-no-capacity", "AlarmActions": [arn], "Namespace": "AWS/SageMaker",
                                                 "MetricName": "NoCapacityInvocationFailures", "Dimensions": ANY,
                                                 "Statistic": "Sum", "Period": 60, "EvaluationPeriods": 1,
                                                 "DatapointsToAlarm": 1, "Threshold": 1,
                                                 "ComparisonOperator": "GreaterThanOrEqualToThreshold",
                                                 "TreatMissingData": "notBreaching"})
        assert stz.enable(aas, cw, "x") == arn


def ANY_POLICY(kind):
    cfg = "TargetTrackingScalingPolicyConfiguration" if kind == "TargetTrackingScaling" else "StepScalingPolicyConfiguration"
    return {"PolicyName": ANY, "ServiceNamespace": "sagemaker", "ResourceId": "inference-component/x",
            "ScalableDimension": stz.DIM, "PolicyType": kind, cfg: ANY}


def test_query_35_1_hour_of_day():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""CREATE TABLE cur2 AS SELECT '2026-11' AS billing_period, 'AmazonEC2' AS line_item_product_code,
                   'BoxUsage:g6.2xlarge' AS line_item_usage_type, ts AS line_item_usage_start_date,
                   CASE WHEN isodow(ts) <= 5 AND hour(ts) BETWEEN 12 AND 23 THEN 2.0 ELSE 1.0 END AS line_item_usage_amount
                   FROM range(TIMESTAMP '2026-11-01', TIMESTAMP '2026-12-01', INTERVAL 1 HOUR) t(ts)""")
    df = sqltest.run(con, HERE / "sql/35-01-instances-by-hour-of-day.sql", cur_table="cur2", instance_type="g6.2xlarge")
    wd = df[df.day_type == "weekday"].set_index("hour_utc")
    assert wd.loc[13, "avg_instances"] == 2.0 and wd.loc[3, "avg_instances"] == 1.0
    assert (df[df.day_type == "weekend"].avg_instances == 1.0).all()
