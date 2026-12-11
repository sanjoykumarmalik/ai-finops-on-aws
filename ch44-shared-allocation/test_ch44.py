import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import allocation as al
import drivers as dv
import companyasaasprod_platform as lp
import snapshot_batch7 as sb
import sqltest

HERE = pathlib.Path(__file__).resolve().parent


def test_prices_from_snapshot():
    p = al.prices()
    assert p["fg_vcpu"] == pytest.approx(0.03238) and p["fg_gb"] == pytest.approx(0.00356)
    assert p["vpce_h"] == pytest.approx(0.01) and p["nat_gb"] == pytest.approx(0.045)
    assert p["alb_h"] == pytest.approx(0.0225) and p["lcu_h"] == pytest.approx(0.008)


def test_pool_by_hand():
    c = al.pool()
    assert c["gateway compute (Fargate)"] == pytest.approx(4 * 730 * (0.03238 + 2 * 0.00356))
    assert c["interface endpoints"] == pytest.approx(24 * 730 * 0.01 + 48.2 * 0.01)
    assert c["NAT gateways"] == pytest.approx(3 * 730 * 0.045 + 9.5 * 0.045)
    assert sum(c.values()) == pytest.approx(1439.26, abs=0.05)


def test_methods_conserve_and_rank():
    rows = al.compare()
    total = sum(al.pool().values())
    for r in rows.values():
        assert sum(r["alloc"].values()) == pytest.approx(total)
    assert rows["proportional"]["worst_dev"] > 1.0 > rows["two-part"]["worst_dev"] > rows["equal"]["worst_dev"]
    act = rows["activity"]["alloc"]
    assert act["extraction"] / lp.OUTCOMES["extraction"] < 0.004 / 5      # Chapter 3 placeholder was 8x high


def test_nat_vs_endpoint():
    n = al.nat_vs_endpoint(48.2)
    assert n["nat"] == pytest.approx(48.2 * 0.045) and n["endpoint"] > 10 * n["nat"]
    assert n["breakeven_gb"] == pytest.approx(3 * 730 * 0.01 / 0.035)
    big = al.nat_vs_endpoint(2000)
    assert big["endpoint"] < big["nat"]


def test_lab_stubbed_and_snapshot_parser():
    logs = boto3.client("logs", region_name="us-east-1")
    s3 = boto3.client("s3", region_name="us-east-1")
    with Stubber(logs) as sl, Stubber(s3) as ss:
        sl.add_response("start_query", {"queryId": "q"}, {"logGroupName": "/companyasaasprod/ai-gateway", "startTime": 1,
                                                          "endTime": 2, "queryString": dv.GATEWAY_QUERY})
        sl.add_response("get_query_results", {"status": "Complete", "results": [
            [{"field": "feature", "value": "extraction"}, {"field": "requests", "value": "1560000"},
             {"field": "gb", "value": "41.0"}],
            [{"field": "feature", "value": "assistant"}, {"field": "requests", "value": "360000"},
             {"field": "gb", "value": "2.3"}]]}, {"queryId": "q"})
        ss.add_response("put_object", {}, {"Bucket": "b", "Key": "allocation-drivers/period=2026-11/drivers.csv",
                                           "Body": ANY, "ServerSideEncryption": "aws:kms"})
        d = dv.gateway_drivers(logs, "/companyasaasprod/ai-gateway", 1, 2, sleep=lambda s: None)
        dv.upload(s3, "b", "2026-11", d)
    assert d["gateway_requests"]["extraction"] == 1_560_000 and d["gateway_gb"]["assistant"] == 2.3
    assert dv.to_csv("2026-11", d).splitlines()[1] == "2026-11,gateway_gb,assistant,2.3"
    lines = ['"FormatVersion","v1.0"', '"Disclaimer","x"', '"Publication Date","x"', '"Version","20261125185832"',
             '"OfferCode","AWSELB"', '"SKU","TermType","PriceDescription","StartingRange","EndingRange","Unit",'
             '"PricePerUnit","Product Family","Location Type","usageType"',
             '"A","OnDemand","alb","0","Inf","LCU-Hrs","0.008","Load Balancer-Application","AWS Region","LCUUsage"',
             '"B","OnDemand","gwlb","0","Inf","LCU-Hrs","0.004","Load Balancer-Gateway","AWS Region","LCUUsage"']
    meta, rows = sb.rows_from(lines, *sb.FILTERS["AWSELB"])
    assert [r["usd_per_unit"] for r in rows] == [0.008]


def test_query_44_1_matches_python():
    con = sqltest.companyasaasprod_db(scale=0.002)
    comp = al.pool()
    cur = [("AmazonECS", "USE1-Fargate-ARM-vCPU-Hours:perCPU", comp["gateway compute (Fargate)"], 0, ""),
           ("AWSELB", "LoadBalancerUsage", comp["load balancer"], 0, ""),
           ("AmazonVPC", "USE1-VpcEndpoint-Hours", comp["interface endpoints"], 0, ""),
           ("AmazonEC2", "NatGateway-Hours", comp["NAT gateways"], 0, ""),
           ("AmazonCloudWatch", "USE1-DataProcessing-Bytes", comp["logs (ingest + storage)"], 0, ""),
           ("AmazonCloudWatch", "CW:MetricMonitorUsage", comp["metrics and alarms"], 0, ""),
           ("AmazonEC2", "BoxUsage:g6.2xlarge", 0, comp["GPU idle capacity"], ""),
           ("AmazonBedrockAgentCore", "USE1-Evaluations:x", comp["evaluation"], 0, "evaluation"),
           ("AmazonAthena", "USE1-DataScannedInTB", comp["cost ledger"], 0, "")]
    vals = ",".join(f"('2026-11','{a}','Usage','{b}',{c},{d}, MAP {{'resourceTags/pool': 'shared-platform', "
                    f"'resourceTags/feature': '{e}'}})" for a, b, c, d, e in cur)
    con.execute(f"""CREATE TABLE c44 AS SELECT * FROM (VALUES {vals}) AS v(billing_period, line_item_product_code,
                    line_item_line_item_type, line_item_usage_type, line_item_unblended_cost,
                    split_line_item_unused_cost, tags)""")
    rows = [(d, f, v) for d, per in lp.DRIVERS.items() for f, v in per.items()]
    con.execute("CREATE TABLE d44 AS SELECT * FROM (VALUES " +
                ",".join(f"('2026-11','{d}','{f}',{v})" for d, f, v in rows) +
                ") AS v(period, driver, feature, amount)")
    df = sqltest.run(con, HERE / "sql/44-01-activity-allocation.sql", cur_table="c44",
                     drivers_table="d44").set_index("feature")
    act = al.allocate("activity")
    for f in lp.FEATURES:
        assert df.loc[f, "allocated_usd"] == pytest.approx(act[f], abs=0.05)
