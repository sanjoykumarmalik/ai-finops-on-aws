#!/usr/bin/env python3
"""Prompt, retrieve, fine-tune or train: an investment model for CompanyASaaSProd extraction.
Chapter 18. Chapters 19, 20 and 23 replace its one-time and quality assumptions with
measured values.

For each option o, per submitted invoice (Chapter 3 formulas, per-option token profile):
  cost_o = model attempts + human review + escapes rework + extra per-invoice cost
  CPSO_o = (cost_o + non-model cost) / success_o
Monthly saving vs the prompt-only baseline P:  S_o = V * (cost_P - cost_o) - fixed_monthly_o
  NPV_o  = sum_{m=1..H} S_o / (1+r)^m  - one_time_o - PV(retraining_o)          (Formula 18.1)
  payback = first month whose cumulative undiscounted S_o covers one_time_o and retraining so far
  V*_o    = volume at which NPV_o = 0                                              (Formula 18.2)
  first_pass*_o = first-pass rate at which NPV_o = 0, other inputs fixed           (Formula 18.3)

Prices [MEASURED] (Chapter 6 and batch3 snapshots, 2026-12-10). Quality effects, hours,
and rates [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
Usage: python3 ch18-customization-decision/customization_payback.py [--volume N] [--json]
"""
import argparse
import copy
import json
import pathlib
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch03-unit-economics")]
from pricing_lookup import PriceBook  # noqa: E402
from tiered_prices import Tiers  # noqa: E402
import cpso_calculator  # noqa: E402

ENG_RATE = 120.0          # USD per loaded engineering hour [ILLUSTRATIVE]
HORIZON = 24              # months
ANNUAL_RATE = 0.10        # discount rate
CLEAN_INPUT = 6000 - 1390  # Chapter 17 S1+S2 token profile
HAIKU = {"price_input": {"offer": "AmazonBedrockFoundationModels", "model": "Claude Haiku 4.5",
                         "usagetype": "USE1-MP:USE1_InputTokenCount-Units"},
         "price_output": {"offer": "AmazonBedrockFoundationModels", "model": "Claude Haiku 4.5",
                          "usagetype": "USE1-MP:USE1_OutputTokenCount-Units"}}
STATIC_PREFIX = 1000       # instructions + JSON schema inside the 6,000-token Chapter 3 prompt [ILLUSTRATIVE]
HAIKU_CACHE_MIN = 4096     # minimum tokens per cache checkpoint, Claude Haiku 4.5 on Bedrock
CACHE_WRITE = {"offer": "AmazonBedrockFoundationModels", "model": "Claude Haiku 4.5",
               "usagetype": "USE1-MP:USE1_CacheWriteInputTokenCount-Units"}
CACHE_READ = {"offer": "AmazonBedrockFoundationModels", "model": "Claude Haiku 4.5",
              "usagetype": "USE1-MP:USE1_CacheReadInputTokenCount-Units"}


def options(tiers):
    ft_tokens = 20_000 * 7_000 * 2          # examples x tokens per example x epochs (Chapter 19)
    ft_train = ft_tokens * tiers.unit("AmazonBedrock", "USE1-NovaLite-Customization-Training", "Nova Lite")
    return {
        "P prompt": {"model": "haiku", "in": CLEAN_INPUT, "out": 800, "first_pass": 0.955, "retry_pass": 0.50,
                     "escape_rate": 0.003, "one_time": 0.0, "fixed_monthly": 0.0, "retrain_every": 0, "retrain_cost": 0.0},
        # The cached prefix (instructions + schema, ~1,000 tokens, plus examples) must reach Claude
        # Haiku 4.5's 4,096-token minimum per cache checkpoint, or nothing is cached at all.
        "F few-shot, cached": {"model": "haiku", "in": CLEAN_INPUT - STATIC_PREFIX, "cached_in": STATIC_PREFIX + 3100,
                               "cache_write_share": 0.001, "out": 800,
                               "first_pass": 0.962, "retry_pass": 0.50, "escape_rate": 0.003,
                               "one_time": 24 * ENG_RATE, "fixed_monthly": 0.0, "retrain_every": 0, "retrain_cost": 0.0},
        "R retrieve vendor examples": {"model": "haiku", "in": CLEAN_INPUT + 1800, "out": 800,
                                       "first_pass": 0.968, "retry_pass": 0.50, "escape_rate": 0.0028,
                                       "extra_per_invoice": "retrieval", "one_time": 160 * ENG_RATE,
                                       "fixed_monthly": 8 * ENG_RATE, "retrain_every": 0, "retrain_cost": 0.0},
        "FT fine-tuned Nova Lite": {"model": "nova-lite-custom", "in": 1800, "out": 700, "first_pass": 0.958,
                                    "retry_pass": 0.45, "escape_rate": 0.003,
                                    "one_time": ft_train + 120 * ENG_RATE, "training_usd": ft_train,
                                    "fixed_monthly": 1.95 + 8 * ENG_RATE,
                                    "retrain_every": 6, "retrain_cost": ft_train + 40 * ENG_RATE},
        "T train own extractor": {"model": "self-hosted", "in": 0, "out": 0, "first_pass": 0.930,
                                  "retry_pass": 0.30, "escape_rate": 0.005,
                                  "one_time": 30 * tiers.unit("AmazonSageMaker", "USE1-Train:ml.g6.xlarge") + 400 * ENG_RATE,
                                  "fixed_monthly": "hosting", "retrain_every": 3,
                                  "retrain_cost": 30 * tiers.unit("AmazonSageMaker", "USE1-Train:ml.g6.xlarge") + 24 * ENG_RATE},
    }


def per_invoice(cfg, prices, tiers, o):
    c = copy.deepcopy(cfg)
    ex = c["extraction"]
    ex["input_tokens"], ex["output_tokens"] = o["in"], o["out"]
    if o["model"] == "haiku":
        refs = HAIKU
    elif o["model"] == "nova-lite-custom":
        refs = {"price_input": {"offer": "AmazonBedrock", "model": "Nova Lite", "usagetype": "USE1-NovaLite-input-tokens"},
                "price_output": {"offer": "AmazonBedrock", "model": "Nova Lite", "usagetype": "USE1-NovaLite-output-tokens"}}
    else:
        refs = HAIKU   # self-hosted: no tokens are billed, so the price is never used
        ex["retry_extra_input_tokens"] = 0
    ex["candidates"] = {"x": {"label": "x", **refs, "first_pass": o["first_pass"], "retry_pass": o["retry_pass"],
                              "escape_rate": o["escape_rate"], "p95_latency_s": 0}}
    r = cpso_calculator.evaluate(c, "x", prices)
    extra = 0.0
    attempts = 1 + (1 - o["first_pass"])
    if o.get("cached_in"):
        if o["cached_in"] < HAIKU_CACHE_MIN:      # below the floor the prefix is billed as plain input
            extra += o["cached_in"] * prices.per_unit_ref(HAIKU["price_input"]) * attempts
        else:
            w = o.get("cache_write_share", 0.0)
            extra += o["cached_in"] * attempts * ((1 - w) * prices.per_unit_ref(CACHE_READ)
                                                  + w * prices.per_unit_ref(CACHE_WRITE))
    if o.get("extra_per_invoice") == "retrieval":
        extra += 1500 * tiers.unit("AmazonBedrock", "USE1-TitanEmbeddingV2-Text-input-tokens") \
            + tiers.unit("AmazonS3", "Vectors-Request-Tier3")
    total = r["total_cost_per_invoice"] + extra
    return {"cost": total, "model_cost": r["model_cost"] + extra, "human_cost": r["human_cost"],
            "rework_cost": r["rework_cost"], "success": r["success_rate"], "cpso": total / r["success_rate"]}


def fixed_monthly(o, prices):
    if o["fixed_monthly"] == "hosting":   # two instances for availability, plus 20 h/month MLOps
        return 2 * 730 * prices.per_unit("AmazonSageMaker", "USE1-Host:ml.g6.xlarge") + 20 * ENG_RATE
    return o["fixed_monthly"]


def npv(saving_monthly, o, horizon=HORIZON, rate=ANNUAL_RATE):
    r = (1 + rate) ** (1 / 12) - 1
    pv, cum, payback = -o["one_time"], -o["one_time"], None
    for m in range(1, horizon + 1):
        retrain = o["retrain_cost"] if o["retrain_every"] and m % o["retrain_every"] == 0 else 0.0
        pv += (saving_monthly - retrain) / (1 + r) ** m
        cum += saving_monthly - retrain
        if payback is None and cum >= 0:
            payback = m
    return pv, payback


def evaluate(cfg, prices, tiers, volume, opts=None):
    opts = opts or options(tiers)
    base = per_invoice(cfg, prices, tiers, opts["P prompt"])
    out = []
    for name, o in opts.items():
        pi = per_invoice(cfg, prices, tiers, o)
        fm = fixed_monthly(o, prices)
        saving = volume * (base["cost"] - pi["cost"]) - fm
        value, payback = npv(saving, o)
        # Formula 18.2: NPV is linear in volume, so solve from two points
        v0, _ = npv(-fm, o)
        slope = (base["cost"] - pi["cost"])
        annuity = sum(1 / (1 + ((1 + ANNUAL_RATE) ** (1 / 12) - 1)) ** m for m in range(1, HORIZON + 1))
        v_star = -v0 / (slope * annuity) if slope > 0 else float("inf")
        cpso_fixed = pi["cpso"] + fm / volume / pi["success"]
        out.append({"option": name, "cpso": cpso_fixed, "per_invoice": pi, "fixed_monthly": fm,
                    "one_time": o["one_time"], "monthly_saving": saving, "npv": value, "payback_month": payback,
                    "breakeven_volume": v_star})
    return out, opts


def breakeven_first_pass(cfg, prices, tiers, volume, name, lo=0.85, hi=0.999):
    opts = options(tiers)
    for _ in range(50):
        mid = (lo + hi) / 2
        o2 = copy.deepcopy(opts)
        o2[name]["first_pass"] = mid
        row = next(r for r in evaluate(cfg, prices, tiers, volume, o2)[0] if r["option"] == name)
        lo, hi = (mid, hi) if row["npv"] < 0 else (lo, mid)
    return (lo + hi) / 2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--volume", type=float, default=None, help="invoices per month (default: tenants total)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(open(ROOT / "common/companyasaasprod_assumptions.yaml"))
    cfg["non_model_costs_per_invoice"]["document_processing"] = cfg["verified_from_later_chapters"]["document_processing"]
    prices, tiers = PriceBook(str(ROOT / cfg["meta"]["pricing_snapshot"])), Tiers()
    volume = a.volume or sum(t["invoices_per_month"] for t in cfg["tenants"])
    rows, opts = evaluate(cfg, prices, tiers, volume)
    fp = {n: breakeven_first_pass(cfg, prices, tiers, volume, n) for n in opts if n != "P prompt"}
    if a.json:
        print(json.dumps({"volume": volume, "rows": rows, "breakeven_first_pass": fp}, indent=2, default=str))
        return rows, fp
    print(f"Volume {volume:,.0f} invoices/month; horizon {HORIZON} months at {ANNUAL_RATE:.0%}; engineering ${ENG_RATE:.0f}/h")
    print(f"Prices: {prices.stamp}. Quality, hours and rates [ILLUSTRATIVE].\n")
    print(f"{'option':<28}{'model $/inv':>12}{'CPSO $':>9}{'one-time $':>12}{'fixed $/mo':>11}{'saving $/mo':>12}"
          f"{'NPV24 $':>11}{'payback':>8}{'V* /mo':>11}{'FP*':>7}")
    for r in rows:
        pb = "-" if r["payback_month"] is None or r["option"].startswith("P") else str(r["payback_month"])
        vs = "-" if r["option"].startswith("P") else ("never" if r["breakeven_volume"] == float("inf") else f"{r['breakeven_volume']:,.0f}")
        f = "-" if r["option"].startswith("P") else f"{fp[r['option']]:.3f}"
        print(f"{r['option']:<28}{r['per_invoice']['model_cost']:>12.5f}{r['cpso']:>9.4f}{r['one_time']:>12,.0f}"
              f"{r['fixed_monthly']:>11,.0f}{r['monthly_saving']:>12,.0f}{r['npv']:>11,.0f}{pb:>8}{vs:>11}{f:>7}")
    return rows, fp


if __name__ == "__main__":
    main()
