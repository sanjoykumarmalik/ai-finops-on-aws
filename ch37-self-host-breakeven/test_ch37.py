import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import bedrock_probe as bp
import breakeven as be
import snapshot_bedrock_oss as sbo
import sqltest
from tiered_prices import BATCH5, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH5)


def test_prices_and_per_request():
    assert T.unit("AmazonBedrock", "USE1-gpt-oss-20b-input-tokens") * 1e6 == pytest.approx(0.07)
    assert T.unit("AmazonBedrock", "USE1-gpt-oss-20b-output-tokens") * 1e6 == pytest.approx(0.30)
    assert be.bedrock_per_request(T) == pytest.approx(3000 * 0.07e-6 + 300 * 0.30e-6)
    assert be.bedrock_per_request(T, "-flex") == pytest.approx(be.bedrock_per_request(T) / 2)


def test_capacity_and_marginal():
    assert be.capacity_rps() == pytest.approx(1 / (3000 / 12000 + 300 / 1800))
    assert be.capacity_rps(2 / 3) == pytest.approx(4.0)
    assert be.marginal_per_request(T) == pytest.approx(1.861 / (be.capacity_rps() * 0.7 * 3600))
    assert be.marginal_per_request(T) > be.bedrock_per_request(T)      # hence no break-even on demand


def test_self_host_floor_and_fixed():
    r = be.self_host(T, 180_000)
    assert r["instance_hours"] == 2 * 730 and r["compute"] == pytest.approx(2 * 730 * 1.861)
    assert r["fixed"] == 4500


def test_formula_37_1():
    assert be.breakeven(T) is None and be.breakeven(T, tier="-flex") is None
    v = be.breakeven(T, cached_share=2 / 3)
    assert 4e7 < v < 5e7
    b, m = be.bedrock_per_request(T), be.marginal_per_request(T, 2 / 3)
    assert v >= 4500 / (b - m)                    # rounding and the 2-instance floor only push V* up
    assert be.self_host(T, v * 1.01, cached_share=2 / 3)["usd"] <= v * 1.01 * b


def test_snapshot_addendum_parser():
    lines = ['"FormatVersion","v1.0"', '"Disclaimer","x"', '"Publication Date","2026-12-04T18:40:17Z"',
             '"Version","20261204184017"', '"OfferCode","AmazonBedrock"',
             '"SKU","TermType","PriceDescription","StartingRange","EndingRange","Unit","PricePerUnit","usageType"',
             '"A","OnDemand","d","0","Inf","1K tokens","0.00007","USE1-gpt-oss-20b-input-tokens"',
             '"B","OnDemand","d","0","Inf","1K tokens","0.00007","USE1-openai.gpt-oss-20b-mantle-input-tokens-standard"',
             '"C","OnDemand","d","0","Inf","1K tokens","0.00015","USE1-gpt-oss-20b-output-tokens-flex"']
    meta, rows = sbo.oss_rows(lines)
    assert meta["Version"] == "20261204184017"
    assert [r["usagetype"] for r in rows] == ["USE1-gpt-oss-20b-input-tokens", "USE1-gpt-oss-20b-output-tokens-flex"]


def test_probe_stubbed():
    brt = boto3.client("bedrock-runtime", region_name="us-east-1")
    with Stubber(brt) as st:
        for tin, tout in ((2900, 280), (3100, 320)):
            st.add_response("converse", {"output": {"message": {"role": "assistant", "content": [{"text": "ok"}]}},
                                         "stopReason": "end_turn", "metrics": {"latencyMs": 900},
                                         "usage": {"inputTokens": tin, "outputTokens": tout, "totalTokens": tin + tout}},
                            {"modelId": bp.MODEL_ID, "messages": ANY, "inferenceConfig": {"maxTokens": 400},
                             "requestMetadata": ANY})
        r = bp.probe(brt, ["a", "b"])
    assert r["mean_input"] == 3000 and r["mean_output"] == 300
    assert r["usd_per_1k_requests"] == pytest.approx(1000 * be.bedrock_per_request(T))


def test_query_37_1():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""CREATE TABLE br AS SELECT * FROM (VALUES
       ('2026-11','AmazonBedrock','Usage','USE1-gpt-oss-20b-input-tokens', '1K tokens', 540000.0, 37.8),
       ('2026-11','AmazonBedrock','Usage','USE1-gpt-oss-20b-output-tokens', '1K tokens', 54000.0, 16.2),
       ('2026-11','AmazonBedrock','Usage','USE1-gpt-oss-120b-input-tokens', '1M tokens', 3.0, 0.45))
       AS v(billing_period, line_item_product_code, line_item_line_item_type, line_item_usage_type,
            pricing_unit, line_item_usage_amount, line_item_unblended_cost)""")
    df = sqltest.run(con, HERE / "sql/37-01-bedrock-volume-vs-breakeven.sql", cur_table="br",
                     in_tok="3000", out_tok="300", breakeven_requests="45400000").set_index("model_family")
    assert df.loc["gpt-oss-20b", "request_equivalents"] == 180000
    assert df.loc["gpt-oss-20b", "share_of_breakeven"] == pytest.approx(180000 / 45.4e6, abs=1e-4)
    assert df.loc["gpt-oss-120b", "request_equivalents"] == 1000
