import copy
import pathlib

import pytest
import yaml

import customization_payback as cp
import sqltest
from pricing_lookup import PriceBook
from tiered_prices import Tiers

ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def ctx():
    cfg = yaml.safe_load(open(ROOT / "common/companyasaasprod_assumptions.yaml"))
    cfg["non_model_costs_per_invoice"]["document_processing"] = cfg["verified_from_later_chapters"]["document_processing"]
    return cfg, PriceBook(str(ROOT / cfg["meta"]["pricing_snapshot"])), Tiers()


def test_training_cost_and_custom_inference_price(ctx):
    cfg, prices, tiers = ctx
    ft = cp.options(tiers)["FT fine-tuned Nova Lite"]
    assert ft["training_usd"] == pytest.approx(560.0)
    # custom-model inference is billed at the base model's rate (different usage type)
    assert tiers.unit("AmazonBedrock", "USE1-NovaLite-input-tokens-custom-model", "Nova Lite") == \
        pytest.approx(prices.per_unit("AmazonBedrock", "USE1-NovaLite-input-tokens", "Nova Lite"))


def test_cache_floor_makes_short_prefix_full_price(ctx):
    cfg, prices, tiers = ctx
    f = cp.options(tiers)["F few-shot, cached"]
    assert f["cached_in"] >= cp.HAIKU_CACHE_MIN
    short = dict(f, cached_in=cp.HAIKU_CACHE_MIN - 1)
    a, b = cp.per_invoice(cfg, prices, tiers, f), cp.per_invoice(cfg, prices, tiers, short)
    assert b["model_cost"] > a["model_cost"] * 1.3


def test_npv_is_zero_at_breakeven_volume(ctx):
    cfg, prices, tiers = ctx
    rows, _ = cp.evaluate(cfg, prices, tiers, 1_200_000)
    ft = next(r for r in rows if r["option"].startswith("FT"))
    at = next(r for r in cp.evaluate(cfg, prices, tiers, ft["breakeven_volume"])[0] if r["option"].startswith("FT"))
    assert abs(at["npv"]) < 1.0


def test_ranking_and_train_never_pays(ctx):
    cfg, prices, tiers = ctx
    rows = {r["option"][:2].strip(): r for r in cp.evaluate(cfg, prices, tiers, 1_200_000)[0]}
    assert rows["R"]["npv"] > rows["F"]["npv"] > rows["FT"]["npv"] > 0 > rows["T"]["npv"]
    assert rows["T"]["breakeven_volume"] == float("inf")
    fp = cp.breakeven_first_pass(cfg, prices, tiers, 1_200_000, "FT fine-tuned Nova Lite")
    assert 0.95 < fp < 0.958


def test_cache_query_runs():
    con = sqltest.companyasaasprod_db()
    df = sqltest.run(con, pathlib.Path(__file__).parent / "sql/18-01-prompt-cache-effectiveness.sql")
    assert "extraction" in set(df.feature)
    assert (df.cache_read_share.fillna(0).between(0, 1)).all()
