#!/usr/bin/env python3
"""How many invoices an evaluation needs, what it costs, and how much evaluation a decision
can afford. Chapter 22.

Sample size to detect a first-pass difference d = p2 - p1 (two-sided alpha, power 1-beta):
  unpaired, per arm  n = (z_a*sqrt(2*pbar*qbar) + z_b*sqrt(p1q1 + p2q2))^2 / d^2         (Formula 22.1)
  paired (McNemar)   n = (z_a*sqrt(pd) + z_b*sqrt(pd - d^2))^2 / d^2                    (Formula 22.2)
     pd = share of invoices where the two models disagree on pass/fail
Run cost = n x (candidate + baseline cost per invoice, batch where the model supports it)
           + gold labels that do not already exist x label cost + engineering hours   (Formula 22.3)
Budget rule: spend on evaluation at most `share` (default 2%) of the decision's 24-month NPV.
A question whose single adequately powered run exceeds that goes to a production canary (Formula 22.4).

Prices [MEASURED] from the Chapter 6 snapshot; effect sizes, disagreement rates and hours
[ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math
import pathlib
import sys
from statistics import NormalDist

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
from pricing_lookup import PriceBook  # noqa: E402

Z = NormalDist().inv_cdf


def n_unpaired(p1, p2, alpha=0.05, power=0.8):
    d = abs(p2 - p1)
    pbar = (p1 + p2) / 2
    num = Z(1 - alpha / 2) * math.sqrt(2 * pbar * (1 - pbar)) + Z(power) * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))
    return math.ceil(num ** 2 / d ** 2)


def n_paired(p1, p2, pd, alpha=0.05, power=0.8):
    d = abs(p2 - p1)
    if pd < d:
        raise ValueError("disagreement rate must be at least the difference")
    num = Z(1 - alpha / 2) * math.sqrt(pd) + Z(power) * math.sqrt(pd - d ** 2)
    return math.ceil(num ** 2 / d ** 2)


CANDIDATES = {  # tokens per invoice for one evaluation call; batch = Bedrock batch inference price
    "haiku-batch": {"in": ("AmazonBedrockFoundationModels", "USE1-MP:USE1_InputTokenCount_Batch-Units", "Claude Haiku 4.5"),
                    "out": ("AmazonBedrockFoundationModels", "USE1-MP:USE1_OutputTokenCount_Batch-Units", "Claude Haiku 4.5"),
                    "tokens_in": 4610, "tokens_out": 800},
    "nova-lite-custom": {"in": ("AmazonBedrock", "USE1-NovaLite-input-tokens", "Nova Lite"),
                         "out": ("AmazonBedrock", "USE1-NovaLite-output-tokens", "Nova Lite"),
                         "tokens_in": 1800, "tokens_out": 700},
}


def per_invoice(prices, key):
    c = CANDIDATES[key]
    return c["tokens_in"] * prices.per_unit(*c["in"]) + c["tokens_out"] * prices.per_unit(*c["out"])


def run_cost(prices, n, candidate, baseline="haiku-batch", new_labels=0, label_usd=3.0, eng_hours=1.0, eng_rate=120.0):
    tokens = n * (per_invoice(prices, candidate) + per_invoice(prices, baseline))
    return {"n": n, "token_usd": tokens, "label_usd": new_labels * label_usd, "eng_usd": eng_hours * eng_rate,
            "total_usd": tokens + new_labels * label_usd + eng_hours * eng_rate}


def budget(npv, per_run_usd, runs_planned, share=0.02):
    """Formula 22.4. If one adequately powered run costs more than the cap, the question cannot
    be answered offline at an acceptable price: answer it with a production canary (Chapter 23)."""
    cap = share * npv
    runs = int(cap // per_run_usd)
    return {"cap_usd": cap, "planned_usd": per_run_usd * runs_planned, "within": per_run_usd * runs_planned <= cap,
            "runs_affordable": runs, "route": "offline" if runs >= 1 else "production canary"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(open(ROOT / "common/companyasaasprod_assumptions.yaml"))
    prices = PriceBook(str(ROOT / cfg["meta"]["pricing_snapshot"]))
    cases = [  # (question, p1, p2, disagreement, candidate, decision NPV from Chapter 18, needs gold labels)
        ("FT Nova Lite >= Haiku (FP* 0.954)", 0.955, 0.954, 0.020, "nova-lite-custom", 150_913, False),
        ("FT escape rate 0.003 vs 0.004 (gold labels)", 0.003, 0.004, 0.006, "nova-lite-custom", 150_913, True),
        ("R retrieval lifts first pass 0.955 -> 0.968", 0.955, 0.968, 0.030, "haiku-batch", 557_265, False),
        ("F few-shot lifts first pass 0.955 -> 0.962", 0.955, 0.962, 0.025, "haiku-batch", 282_392, False),
    ]
    out = []
    for q, p1, p2, pd, cand, npv, gold in cases:
        nu, np_ = n_unpaired(p1, p2), n_paired(p1, p2, pd)
        # first pass is measured by the deterministic validators: no labels needed.
        # an escape is a validated-but-wrong result: only a gold label reveals it.
        rc = run_cost(prices, np_, cand, new_labels=np_ if gold else 0)
        b = budget(npv, rc["total_usd"], runs_planned=4)
        out.append({"question": q, "n_unpaired_per_arm": nu, "n_paired": np_, **rc, **b})
    if a.json:
        print(json.dumps(out, indent=2))
        return out
    print(f"Prices: {prices.stamp}. alpha 0.05, power 0.8. Effects and disagreement rates [ILLUSTRATIVE].\n")
    print(f"{'question':<44}{'n unpaired/arm':>15}{'n paired':>10}{'tokens $':>10}{'run $':>9}{'cap $':>8}{'runs':>6}  route")
    for r in out:
        print(f"{r['question']:<44}{r['n_unpaired_per_arm']:>15,}{r['n_paired']:>10,}{r['token_usd']:>10,.0f}"
              f"{r['total_usd']:>9,.0f}{r['cap_usd']:>8,.0f}{r['runs_affordable']:>6}  {r['route']}")
    return out


if __name__ == "__main__":
    main()
