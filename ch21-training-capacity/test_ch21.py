import datetime as dt

import boto3
import pytest
from botocore.stub import ANY, Stubber

import capacity_risk as cr
import find_offerings as fo
from tiered_prices import Tiers

KW = dict(region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
NOW = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)


def test_flops_rule_and_prices():
    assert cr.node_hours() == pytest.approx(842.6, abs=1)
    t = Tiers()
    assert t.unit("AmazonEC2", "BoxUsage:p5.48xlarge") == 55.04
    assert t.unit("AmazonSageMaker", "USE1-Cluster:ml.p5.48xlarge") / 55.04 == pytest.approx(1.2, abs=0.001)


def test_block_length_tradeoff_and_newsvendor():
    rows, s = cr.evaluate(Tiers())
    blocks = [r for r in rows if r["option"].startswith("Capacity Block")]
    best = min(blocks, key=lambda r: r["expected_usd"])
    assert best["option"] == "Capacity Block 5 d"
    assert 4 * 24 < s["b_star_hours"] < 5 * 24          # newsvendor B* falls inside the 5-day block
    assert blocks[0]["p_overflow"] > 0.5 > blocks[1]["p_overflow"]
    # a block nobody overflows costs about the same as on-demand: reservation is not a discount by itself
    ec2 = next(r for r in rows if r["option"].startswith("EC2"))
    assert abs(blocks[3]["expected_usd"] - ec2["expected_usd"]) / ec2["expected_usd"] < 0.1


def test_expensive_block_loses():
    rows, _ = cr.evaluate(Tiers(), block_rate_ratio=0.95)
    ec2 = next(r for r in rows if r["option"].startswith("EC2"))
    assert min(r["expected_usd"] for r in rows if r["option"].startswith("Capacity")) > ec2["expected_usd"]


def test_offerings_effective_rate():
    ec2 = boto3.client("ec2", **KW)
    st = Stubber(ec2)
    st.add_response("describe_capacity_block_offerings", {"CapacityBlockOfferings": [
        {"CapacityBlockOfferingId": "cb-1", "InstanceType": "p5.48xlarge", "AvailabilityZone": "us-east-1a",
         "InstanceCount": 8, "StartDate": NOW, "EndDate": NOW + dt.timedelta(days=5),
         "CapacityBlockDurationHours": 120, "UpfrontFee": "31699.20", "CurrencyCode": "USD", "Tenancy": "default"}]},
        {"InstanceType": "p5.48xlarge", "InstanceCount": 8, "CapacityDurationHours": 120,
         "StartDateRange": NOW, "EndDateRange": ANY})
    with st:
        rows = fo.block_offerings(ec2, "p5.48xlarge", 8, 5, NOW, NOW + dt.timedelta(weeks=8))
    assert rows[0]["effective_rate"] == pytest.approx(33.02)
    sm = boto3.client("sagemaker", **KW)
    st2 = Stubber(sm)
    st2.add_response("search_training_plan_offerings", {"TrainingPlanOfferings": [
        {"TrainingPlanOfferingId": "tpo-1", "TargetResources": ["training-job"], "DurationHours": 120,
         "UpfrontFee": "38016.00", "CurrencyCode": "USD",
         "ReservedCapacityOfferings": [{"InstanceType": "ml.p5.48xlarge", "InstanceCount": 8}]}]},
        {"InstanceType": "ml.p5.48xlarge", "InstanceCount": 8, "StartTimeAfter": NOW, "EndTimeBefore": ANY,
         "DurationHours": 120, "TargetResources": ["training-job"]})
    with st2:
        p = fo.plan_offerings(sm, "ml.p5.48xlarge", 8, 5, NOW, NOW + dt.timedelta(weeks=8))
    assert p[0]["effective_rate"] == pytest.approx(39.6)


def test_purchase_is_dry_run_only():
    ec2 = boto3.client("ec2", **KW)
    st = Stubber(ec2)
    st.add_client_error("purchase_capacity_block", service_error_code="DryRunOperation", http_status_code=412,
                        expected_params={"CapacityBlockOfferingId": "cb-1", "InstancePlatform": "Linux/UNIX", "DryRun": True})
    with st:
        assert fo.dry_run_purchase(ec2, "cb-1").startswith("permitted")
