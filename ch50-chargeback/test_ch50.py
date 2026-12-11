import datetime as dt
import pathlib

import boto3
import pytest
from botocore.stub import Stubber

import pricing as pr
import metering as me
import sqltest

HERE = pathlib.Path(__file__).resolve().parent
LIC = "arn:aws:license-manager::294406891311:license:l-0123456789abcdef0123456789abcdef"


def test_cogs_reconciles_to_chapter_45():
    c = pr.cogs()
    assert sum(v["AI"] for v in c.values()) == pytest.approx(18_491 + 10_224, abs=2)    # + Chapter 25 policy D
    assert sum(v["rework"] for v in c.values()) == pytest.approx(1_200_000 * 0.0017 * 30, rel=1e-6)
    assert pr.REVIEW_USD == pytest.approx(3.0)
    assert c["t-companyc"]["per invoice"] > c["t-companyb"]["per invoice"]
    assert all(v["floor"] < pr.PRICE[pr.PLAN[t]] for t, v in c.items())


def test_schemes():
    seat, outcome, token = (pr.margins(s) for s in ("per seat", "per outcome", "per token"))
    assert seat["t-companyb"] < 0 and seat["t-longtail"] > 0.9
    assert min(outcome.values()) >= pr.TARGET_MARGIN > min(token.values())
    assert pr.decide() == "per outcome" and 30 < pr.markup_per_token() < 50
    assert sum(pr.revenue("per seat").values()) == pytest.approx(sum(pr.revenue("per outcome").values()))


def test_addon_floor():
    assert pr.addon_floor(197) == pytest.approx(656.67, abs=0.01)


def test_query_50_1():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("CREATE TABLE st AS SELECT * FROM (VALUES ('2026-11','t-companyb','model: extraction',8000.0),"
                "('2026-11','t-companyb','platform share',473.0),('2026-11','t-companyc','model: extraction',5053.0),"
                "('2026-11','unattributed','unattributed',37.0)) v(period, tenant_id, line, cost)")
    con.execute("CREATE TABLE hu AS SELECT * FROM (VALUES ('2026-11','t-companyb',100003.0),('2026-11','t-companyc',64842.0))"
                " v(period, tenant_id, human_usd)")
    con.execute("CREATE TABLE rv AS SELECT * FROM (VALUES ('2026-11','t-companyb',600000,420000.0),"
                "('2026-11','t-companyc',250000,200000.0)) v(period, tenant_id, outcomes, revenue_usd)")
    df = sqltest.run(con, HERE / "sql/50-01-tenant-margin.sql", statement_table="st", human_table="hu",
                     revenue_table="rv", target_margin="0.70", period="2026-11")
    b = df.set_index("tenant_id")
    assert b.loc["t-companyb", "gross_margin"] == pytest.approx(0.7417, abs=1e-4) and b.loc["t-companyb", "status"] == "ok"
    assert b.loc["t-companyc", "status"] == "below target" and b.loc["t-companyc", "floor_per_outcome"] == pytest.approx(0.932, abs=1e-3)


def test_records():
    h = dt.datetime(2026, 12, 10, 14, tzinfo=dt.timezone.utc)
    lic = {"t-companyd": ("444455556666", LIC)}
    r = me.records(h, {"t-companyd": 212, "t-companyb": 2400, "t-x": 0}, lic)
    assert r == [{"Timestamp": h, "CustomerAWSAccountId": "444455556666", "LicenseArn": LIC,
                  "Dimension": "invoices_posted", "Quantity": 212}]


def test_meter_batches_and_retries():
    mm = boto3.client("meteringmarketplace", region_name="us-east-1")
    h = dt.datetime(2026, 12, 10, 14, tzinfo=dt.timezone.utc)
    recs = [{"Timestamp": h, "CustomerAWSAccountId": f"{100000000000 + i}", "LicenseArn": LIC,
             "Dimension": "invoices_posted", "Quantity": 5} for i in range(30)]
    ok = lambda rs: {"Results": [{"UsageRecord": x, "MeteringRecordId": "m", "Status": "Success"} for x in rs]}
    with Stubber(mm) as s:
        s.add_response("batch_meter_usage", {**ok(recs[:24]), "UnprocessedRecords": [recs[24]]}, {"UsageRecords": recs[:25]})
        s.add_response("batch_meter_usage", ok(recs[25:]), {"UsageRecords": recs[25:]})
        s.add_response("batch_meter_usage", ok([recs[24]]), {"UsageRecords": [recs[24]]})
        assert me.meter(mm, recs) == {"Success": 30}
