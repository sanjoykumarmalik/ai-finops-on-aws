#!/usr/bin/env python3
"""Cost per successful outcome (CPSO) calculator for CompanyASaaSProd invoice extraction.

Chapter 3, "AI Unit Economics". Also used in Chapters 25, 53 and 54.

Status: [TESTED-OFFLINE] Pure Python; reads the pricing snapshot and the
assumptions file. Results are [ILLUSTRATIVE] because the quality numbers in
common/companyasaasprod_assumptions.yaml are illustrative, not measured.

Usage:
  python3 ch03-unit-economics/cpso_calculator.py
  python3 ch03-unit-economics/cpso_calculator.py --baseline claude-haiku-4-5 --json
  python3 ch03-unit-economics/cpso_calculator.py --set nova-lite.first_pass=0.955 --set nova-lite.escape_rate=0.003
"""
import argparse
import json
import pathlib
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "common"))
from pricing_lookup import PriceBook  # noqa: E402


def evaluate(cfg, model_key, prices):
    """Expected cost and success per ONE submitted invoice."""
    ex = cfg["extraction"]
    m = ex["candidates"][model_key]
    hr = cfg["human_review"]
    p_in = prices.per_unit_ref(m["price_input"])
    p_out = prices.per_unit_ref(m["price_output"])

    # Formula 3.2: cost of one model attempt
    c_attempt = ex["input_tokens"] * p_in + ex["output_tokens"] * p_out
    c_retry = (ex["input_tokens"] + ex["retry_extra_input_tokens"]) * p_in + ex["output_tokens"] * p_out

    fail_first = 1 - m["first_pass"]
    fixed_by_retry = fail_first * m["retry_pass"] if ex["max_retries"] >= 1 else 0.0
    to_human = fail_first - fixed_by_retry
    validated_by_model = m["first_pass"] + fixed_by_retry

    model_cost = c_attempt + fail_first * c_retry
    human_cost = to_human * hr["minutes_per_invoice"] / 60 * hr["loaded_cost_per_hour"]
    escapes = validated_by_model * m["escape_rate"]
    rework_cost = escapes * cfg["escapes"]["rework_cost_per_escape"]
    non_model = sum(cfg["non_model_costs_per_invoice"].values())

    # Formula 3.4: successful outcomes per submitted invoice
    success = validated_by_model * (1 - m["escape_rate"]) + to_human * hr["within_sla_share"]

    total = model_cost + human_cost + rework_cost + non_model
    return {
        "model": model_key,
        "label": m["label"],
        "cost_per_attempt": c_attempt,
        "model_cost": model_cost,
        "human_review_rate": to_human,
        "human_cost": human_cost,
        "escape_rate_effective": escapes,
        "rework_cost": rework_cost,
        "non_model_cost": non_model,
        "total_cost_per_invoice": total,
        "success_rate": success,
        "cpso": total / success,          # Formula 3.1
        "model_share_of_cpso": model_cost / total,
        "p95_latency_s": m["p95_latency_s"],
    }


def breakeven_human_rate_delta(base, cand, cfg):
    """Formula 3.6: extra human-review rate that erases the model saving."""
    hr = cfg["human_review"]
    cost_per_review = hr["minutes_per_invoice"] / 60 * hr["loaded_cost_per_hour"]
    return (base["model_cost"] - cand["model_cost"]) / cost_per_review


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assumptions", default=str(HERE.parent / "common/companyasaasprod_assumptions.yaml"))
    ap.add_argument("--baseline", default="claude-haiku-4-5")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--set", action="append", default=[], metavar="MODEL.FIELD=VALUE",
                    help="override a candidate's quality field, e.g. nova-lite.first_pass=0.955")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.assumptions))
    for item in args.set:
        key, value = item.split("=", 1)
        model, field = key.split(".", 1)
        cfg["extraction"]["candidates"][model][field] = float(value)
    prices = PriceBook(cfg["meta"]["pricing_snapshot"])
    monthly = sum(t["invoices_per_month"] for t in cfg["tenants"])

    results = [evaluate(cfg, k, prices) for k in cfg["extraction"]["candidates"]]
    base = next(r for r in results if r["model"] == args.baseline)

    if args.json:
        print(json.dumps({"pricing": prices.stamp, "monthly_invoices": monthly, "results": results}, indent=2))
        return

    print(f"Pricing: {prices.stamp}")
    print(f"Volume: {monthly:,} submitted invoices/month   [ILLUSTRATIVE quality assumptions]\n")
    hdr = f"{'model':<18}{'$/attempt':>11}{'model $':>10}{'human%':>8}{'human $':>9}{'rework $':>9}{'success%':>9}{'CPSO $':>9}{'model%CPSO':>11}{'monthly $':>12}"
    print(hdr)
    print("-" * len(hdr))
    for r in results:
        print(f"{r['model']:<18}{r['cost_per_attempt']:>11.6f}{r['model_cost']:>10.5f}"
              f"{r['human_review_rate']*100:>7.2f}%{r['human_cost']:>9.4f}{r['rework_cost']:>9.4f}"
              f"{r['success_rate']*100:>8.2f}%{r['cpso']:>9.4f}{r['model_share_of_cpso']*100:>10.1f}%"
              f"{r['total_cost_per_invoice']*monthly:>12,.0f}")
    print()
    for r in results:
        if r is base:
            continue
        be = breakeven_human_rate_delta(base, r, cfg)
        actual = r["human_review_rate"] - base["human_review_rate"]
        print(f"{r['model']} vs {base['model']}: model cost {r['model_cost']/base['model_cost']*100:.1f}% of baseline; "
              f"breakeven extra human-review rate {be*100:.2f} pp; assumed {actual*100:.2f} pp; "
              f"CPSO change {(r['cpso']/base['cpso']-1)*100:+.1f}%")


if __name__ == "__main__":
    main()
