import pathlib
import sys

import boto3
import pytest
from botocore.stub import Stubber

import instance_shapes as ish
import right_size as rs
from tiered_prices import BATCH5, Tiers

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "ch13-cost-categories"))
import ch13_offline  # noqa: E402
import sqltest  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH5)


def test_shapes_match_price_list_attributes():
    rows = {r["instance_type"]: r for r in T.data["offers"]["AmazonEC2"]["rows"]}
    for inst, (vcpu, gib, acc, _) in rs.SHAPES.items():
        assert (int(rows[inst]["vcpu"]), int(rows[inst]["memory"].split()[0]), int(rows[inst]["gpu"])) == (vcpu, gib, acc)


def test_constraints_fail_for_the_right_reasons():
    r = rs.plan(T)["rows"]
    assert any("GiB" in f for f in r["A 2 x g6.xlarge shared"]["failures"])
    assert any("Inferentia2" in f for f in r["E 2 x inf2.xlarge shared"]["failures"])
    assert not r["B 2 x g6.2xlarge shared"]["failures"] and not r["F split: 2 x g6.xlarge layout + 2 x inf2.xlarge reranker"]["failures"]
    one = rs.check([("g6.2xlarge", 1, ["doc-layout", "reranker"])], T)
    assert any("fewer than 2" in f for f in one["failures"])


def test_chosen_layout_and_saving_by_hand():
    p = rs.plan(T)
    assert p["best"] == "B 2 x g6.2xlarge shared"
    assert p["rows"][p["best"]]["usd"] == pytest.approx(2 * 0.9776 * 730)
    assert p["eval"]["hours_per_day"] == pytest.approx(400_000 / (32 / 0.516) / 3600, rel=1e-6)
    assert p["saving_usd"] == pytest.approx(4.6016 * 730 - 2 * 0.9776 * 730 - p["eval"]["usd"])


def test_headroom_is_computed_with_one_instance_lost():
    d = rs.check([("g6.2xlarge", 3, ["reranker"])], T)["detail"]["g6.2xlarge"]
    d2 = rs.check([("g6.2xlarge", 2, ["reranker"])], T)["detail"]["g6.2xlarge"]
    assert d2["vcpu_at_peak"] == pytest.approx(2 * d["vcpu_at_peak"])


def test_instance_shapes_lab_stubbed():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    with Stubber(ec2) as st:
        st.add_response("describe_instance_types", {"InstanceTypes": [
            {"InstanceType": "g6.2xlarge", "VCpuInfo": {"DefaultVCpus": 8}, "MemoryInfo": {"SizeInMiB": 32768},
             "GpuInfo": {"Gpus": [{"Name": "L4", "Manufacturer": "NVIDIA", "Count": 1}]}},
            {"InstanceType": "inf2.xlarge", "VCpuInfo": {"DefaultVCpus": 4}, "MemoryInfo": {"SizeInMiB": 16384},
             "NeuronInfo": {"NeuronDevices": [{"Count": 1, "Name": "Inferentia2"}]}}]},
            {"InstanceTypes": ["g6.2xlarge", "inf2.xlarge"]})
        live = ish.shapes(ec2, ["g6.2xlarge", "inf2.xlarge"])
    assert live == {"g6.2xlarge": (8, 32, 1, "L4"), "inf2.xlarge": (4, 16, 1, "Inferentia2")}
    assert ish.differences(live, {"g6.2xlarge": (8, 32, 1, "L4"), "inf2.xlarge": (4, 32, 1, "Inferentia2")}) == {
        "inf2.xlarge": ((4, 32, 1, "Inferentia2"), (4, 16, 1, "Inferentia2"))}


def test_query_34_1_before_and_after():
    con = ch13_offline.build(scale=0.01)
    con.execute("""INSERT INTO cur BY NAME SELECT billing_period, line_item_product_code, 'Usage' AS line_item_line_item_type,
                   'BoxUsage:g6.2xlarge' AS line_item_usage_type, 'i-new' || CAST(n AS VARCHAR) AS line_item_resource_id,
                   24.0 AS line_item_usage_amount, 24 * 0.9776 AS line_item_unblended_cost,
                   MAP {'resourceTags/user:feature': 'extraction'} AS tags
                   FROM (SELECT * FROM cur WHERE line_item_usage_type = 'BoxUsage:g6.12xlarge' LIMIT 1), range(2) r(n)""")
    df = sqltest.run(con, HERE / "sql/34-01-accelerated-instance-hours.sql").set_index("instance_type")
    assert df.loc["g6.2xlarge", "instances"] == 2 and df.loc["g6.2xlarge", "usd_per_hour"] == pytest.approx(0.9776)
    assert df.loc["g6.12xlarge", "feature"] == "untagged"
