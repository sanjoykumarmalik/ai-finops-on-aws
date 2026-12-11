import datetime as dt
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import companyasaasprod_traffic as lt
import snapshot_batch4 as sb
import tier_metrics as tm
import tier_planner as tp
from tiered_prices import BATCH4, Tiers

HERE = pathlib.Path(__file__).resolve().parent

T = Tiers(BATCH4)


def test_tier_ratios_from_price_list():
    std = tp.token_mode_cost(T, "nova-2-lite", "standard", 1e6, 0)
    assert tp.token_mode_cost(T, "nova-2-lite", "flex", 1e6, 0) == pytest.approx(0.5 * std)
    assert tp.token_mode_cost(T, "nova-2-lite", "priority", 1e6, 0) == pytest.approx(1.75 * std)
    h = tp.token_mode_cost(T, "claude-haiku-4-5", "standard", 1e6, 1e6)
    assert tp.token_mode_cost(T, "claude-haiku-4-5", "global", 1e6, 1e6) == pytest.approx(h / 1.1)
    assert tp.token_mode_cost(T, "claude-haiku-4-5", "batch", 1e6, 1e6) == pytest.approx(h / 2)


def test_reserved_breakeven_utilization():
    p = T.unit("AmazonBedrockFoundationModels", "USE1-MP:USE1_InputTokenCount-Units", "Claude Haiku 4.5")
    for months, u in ((1, 1.0), (3, 0.9)):
        r = tp.reserved_rate(T, "claude-haiku-4-5", months, "in")
        assert r / (60_000 * p) == pytest.approx(u)       # Formula 24.1


def test_plan_respects_latency_and_residency():
    rows = {r["class"]: r for r in tp.plan(T)}
    assert rows["extraction-companyb"]["choice"] == "standard"         # no batch for minutes, no global for US-only
    assert rows["extraction-standard"]["choice"] == "standard"      # 4 business hours: no batch
    assert rows["extraction-weekend"]["choice"] == "batch"
    assert rows["evaluation"]["choice"] == "batch"
    assert rows["assistant"]["options"]["provisioned-6m (1 MU)"] > 400 * rows["assistant"]["options"]["standard"]
    assert rows["extraction-companyb"]["options"]["reserved-3m"] > rows["extraction-companyb"]["options"]["standard"]


def test_overflow_share_from_metrics():
    cw = boto3.client("cloudwatch", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
    st = Stubber(cw)
    st.add_response("get_metric_data", {"MetricDataResults": [
        {"Id": "q", "Label": "us.anthropic.claude-haiku-4-5 reserved reserved", "Values": [800.0, 100.0], "StatusCode": "Complete"},
        {"Id": "q", "Label": "us.anthropic.claude-haiku-4-5 reserved default", "Values": [100.0], "StatusCode": "Complete"},
        {"Id": "q", "Label": "us.anthropic.claude-haiku-4-5 default default", "Values": [5000.0], "StatusCode": "Complete"}]},
        {"MetricDataQueries": ANY, "StartTime": ANY, "EndTime": ANY})
    now = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
    with st:
        totals = tm.query(cw, now - dt.timedelta(days=7), now)
    assert tm.overflow_share(totals) == pytest.approx(0.1)


def test_snapshot_filter_and_traffic_shape():
    csv_text = "\n".join([
        '"FormatVersion","v1.0"', '"Disclaimer","x"', '"Publication Date","2026-12-04T18:40:17Z"', '"Version","20261204184017"',
        '"OfferCode","AmazonBedrock"',
        '"SKU","TermType","PriceDescription","StartingRange","EndingRange","Unit","PricePerUnit","usageType","Model"',
        '"A","OnDemand","x","0","Inf","1K tokens","0.00006","USE1-NovaLite-input-tokens","Nova Lite"',
        '"B","OnDemand","x","0","Inf","1K tokens","0.00006","USW2-NovaLite-input-tokens","Nova Lite"',
        '"C","Reserved","x","0","Inf","1K tokens","0.00001","USE1-NovaLite-input-tokens","Nova Lite"'])
    meta, rows = sb.rows_from_csv(csv_text, None, r"^USE1-NovaLite")
    assert meta["Version"] == "20261204184017" and [r["usagetype"] for r in rows] == ["USE1-NovaLite-input-tokens"]
    s = lt.hourly_shape()
    assert len(s) == lt.HOURS and sum(s) / len(s) == pytest.approx(1.0) and max(s) > 3


def test_query_24_1_classifies_modes():
    import sqltest
    con = sqltest.companyasaasprod_db(scale=0.002)
    extra = [("USE1-MP:USE1_InputTokenCount_Batch-Units", "Claude Haiku 4.5", 10.0),
             ("USE1-MP:USE1_InputTokenCount_Global-Units", "Claude Haiku 4.5", 5.0),
             ("USE1-MP:USE1_Reserved_3Month_InputTPM_Geo-Units", "Claude Haiku 4.5", 7.0),
             ("USE1-Nova2.0Lite-input-tokens-flex-cross-region-global", "Nova 2.0 Lite", 3.0),
             ("USE1-NovaLite-ProvisionedThroughput-6months-ModelUnits", "Nova Lite", 30.25),
             ("USE1-Guardrail-ContentPolicyUnitsConsumed", None, 99.0)]
    for ut, model, cost in extra:
        con.execute("""INSERT INTO cur (billing_period, line_item_line_item_type, product_product_family,
                       line_item_usage_type, line_item_usage_amount, line_item_unblended_cost, product)
                       VALUES ('2026-11', 'Usage', 'Amazon Bedrock', ?, 1, ?, MAP {'model': ?})""",
                    [ut, cost, model or ""])
    df = sqltest.run(con, HERE / "sql/24-01-bedrock-spend-by-mode.sql")
    got = {(r.model, r.mode, r.scope): r.cost_usd for r in df.itertuples()}
    assert got[("Claude Haiku 4.5", "batch", "geographic")] == 10.0
    assert got[("Claude Haiku 4.5", "standard", "global")] == 5.0
    assert got[("Claude Haiku 4.5", "reserved", "geographic")] == 7.0
    assert got[("Nova 2.0 Lite", "flex", "global")] == 3.0
    assert got[("Nova Lite", "provisioned", "geographic")] == 30.25
    assert ("", "standard", "geographic") not in got                      # guardrails excluded
    assert got[("Claude Haiku 4.5", "standard", "geographic")] > 0
    assert abs(df.share_of_bedrock.sum() - 1) < 0.01
