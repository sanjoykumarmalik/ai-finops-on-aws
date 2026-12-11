import datetime as dt

import boto3
import pytest
from botocore.stub import ANY, Stubber

import bucket_inventory
import lifecycle_cost as lc

KW = dict(region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")


def test_rates_from_price_list():
    assert lc.RATE["STANDARD"] == 0.023 and lc.RATE["GLACIER_IR"] == 0.004
    assert lc.RATE["DEEP_ARCHIVE"] == 0.00099
    assert lc.TRANSITION["DEEP_ARCHIVE"] == pytest.approx(0.05 / 1000)


def test_policy_ranking():
    tot = {n: sum(lc.simulate(p, datasets=lc.DATASETS_FOR.get(n, lc.DATASETS))[0]) for n, p in lc.POLICIES.items()}
    p0, p1, p2, p3, p4 = (tot[n] for n in lc.POLICIES)
    assert p4 < p3 < p1 < p2 < p0


def test_deep_archive_transition_payback_for_250kb_objects():
    kb = 250
    gb = kb / 1024 ** 2
    saving = gb * (lc.RATE["GLACIER_IR"] - lc.RATE["DEEP_ARCHIVE"]) - (
        lc.GDA_OVERHEAD_STD_GB * lc.RATE["STANDARD"] + lc.GDA_OVERHEAD_GDA_GB * lc.RATE["DEEP_ARCHIVE"])
    payback_months = lc.TRANSITION["DEEP_ARCHIVE"] / saving
    assert payback_months > 72   # longer than the 6 years left in a 7-year retention


def test_small_objects_never_transition():
    d = {"tiny": {"objects": 1000, "kb": 64, "read_after_90d": 0}}
    pol = {"tiny": {"steps": [(0, "STANDARD"), (1, "DEEP_ARCHIVE")], "expire": None}}
    _, parts = lc.simulate(pol, months=6, datasets=d)
    assert parts["transitions"] == 0 and parts["gda_overhead"] == 0


def test_inventory_flags_small_objects():
    cw = boto3.client("cloudwatch", **KW)
    now = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
    results = [{"Id": f"s{i}", "Label": st, "Timestamps": [now], "Values": [100 * 1024 ** 3 if st == "StandardStorage" else 0.0],
                "StatusCode": "Complete"} for i, st in enumerate(bucket_inventory.STORAGE_TYPES)]
    results.append({"Id": "objects", "Label": "objects", "Timestamps": [now], "Values": [2_000_000.0], "StatusCode": "Complete"})
    with Stubber(cw) as s:
        s.add_response("get_metric_data", {"MetricDataResults": results}, {"MetricDataQueries": ANY, "StartTime": ANY, "EndTime": ANY})
        inv = bucket_inventory.inventory(cw, "companyasaasprod-bedrock-logs", now)
    assert inv["small_objects_warning"] and inv["usd_month"] == pytest.approx(2.3)
