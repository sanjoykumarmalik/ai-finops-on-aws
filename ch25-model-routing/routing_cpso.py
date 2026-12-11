#!/usr/bin/env python3
"""Cost per successful outcome (CPSO) of CompanyASaaSProd routing policies. Chapter 25.

A policy says, for each invoice segment, which model makes the first attempt and which model
makes the one retry after a validator failure. Per segment, using Chapter 3's formulas:

  attempt(m)  = (input x f_m) x p_in + (output x f_m + thinking_m) x p_out       f_m = token factor
  model cost  = attempt(first) + (1 - FP_first) x attempt(retry, + retry tokens)
  fixed       = (1 - FP_first) x RP_retry            (RP = retry pass; escalation uses its own rate)
  to human    = (1 - FP_first) - fixed
  escapes     = FP_first x E_first + fixed x E_retry
  cost        = model + to_human x review + escapes x rework + non-model
  successes   = FP_first x (1 - E_first) + fixed x (1 - E_retry) + to_human x within-SLA share
  CPSO        = sum(cost) / sum(successes) over segments weighted by share

Formula 25.1 (quality tolerance of a cheaper model): a model that saves dc per invoice in model
cost stays ahead only while  d(review rate) x C_review + d(escape rate) x C_rework < dc.
With review fixed:  d(escape)* = dc / C_rework.  With escapes fixed:  d(review)* = dc / C_review.

Formula 25.2 (router fee): a router that charges F per request and moves share s of requests from a
model costing c_hi to one costing c_lo pays for itself only when  s > F / (c_hi - c_lo).

Prices: batch4 snapshot, us-east-1, 2026-12-10 [MEASURED]. Quality: routing_assumptions.yaml
[ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import pathlib
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "common"))
from tiered_prices import BATCH4, Tiers  # noqa: E402

BASE_IN, BASE_OUT = 4610, 800          # Chapter 17 cleaned prompt, Claude Haiku 4.5 tokens


def load(path=HERE / "routing_assumptions.yaml"):
    cfg = yaml.safe_load(pathlib.Path(path).read_text())
    led = yaml.safe_load((ROOT / "common/companyasaasprod_assumptions.yaml").read_text())
    hr = led["human_review"]
    cfg["review_cost"] = hr["minutes_per_invoice"] / 60 * hr["loaded_cost_per_hour"]
    cfg["within_sla"] = hr["within_sla_share"]
    cfg["rework_cost"] = led["escapes"]["rework_cost_per_escape"]
    cfg["non_model"] = (led["verified_from_later_chapters"]["document_processing"]
                        + led["non_model_costs_per_invoice"]["platform_share"])
    return cfg


def attempt_cost(cfg, t, model, extra_in=0):
    m = cfg["models"][model]
    p = m["price"]
    p_in, p_out = t.unit(p["offer"], p["input"], p["model"]), t.unit(p["offer"], p["output"], p["model"])
    f = m["token_factor"]
    return (BASE_IN + extra_in) * f * p_in + (BASE_OUT * f + m["thinking_tokens"]) * p_out


def segment(cfg, t, seg, first, retry):
    q1 = cfg["models"][first]["quality"][seg]
    q2 = cfg["models"][retry]["quality"][seg]
    rp = cfg["escalation_retry_pass"][seg] if retry != first else q1["retry_pass"]
    fail = 1 - q1["first_pass"]
    model = attempt_cost(cfg, t, first) + fail * attempt_cost(cfg, t, retry, cfg["retry_extra_input_tokens"])
    fixed = fail * rp
    human = fail - fixed
    escapes = q1["first_pass"] * q1["escape_rate"] + fixed * q2["escape_rate"]
    cost = model + human * cfg["review_cost"] + escapes * cfg["rework_cost"] + cfg["non_model"]
    succ = (q1["first_pass"] * (1 - q1["escape_rate"]) + fixed * (1 - q2["escape_rate"])
            + human * cfg["within_sla"])
    return {"model": model, "review_rate": human, "escape_rate": escapes, "cost": cost, "success": succ}


POLICIES = {
    "A all Haiku 4.5 (baseline)": {"known": ("claude-haiku-4-5",) * 2, "novel": ("claude-haiku-4-5",) * 2},
    "B known -> Nova Lite": {"known": ("nova-lite",) * 2, "novel": ("claude-haiku-4-5",) * 2},
    "C escalate failures -> Sonnet 5.5": {"known": ("claude-haiku-4-5", "claude-sonnet-5-5"),
                                          "novel": ("claude-haiku-4-5", "claude-sonnet-5-5")},
    "D C + novel -> Sonnet 5.5": {"known": ("claude-haiku-4-5", "claude-sonnet-5-5"),
                                  "novel": ("claude-sonnet-5-5",) * 2},
    "E all Sonnet 5.5": {"known": ("claude-sonnet-5-5",) * 2, "novel": ("claude-sonnet-5-5",) * 2},
    "F all Haiku 5.5 (parity, unmeasured)": {"known": ("claude-haiku-5-5",) * 2, "novel": ("claude-haiku-5-5",) * 2},
}


def evaluate(cfg, t, policy):
    n = cfg["invoices_per_month"]
    tot = {"model": 0.0, "cost": 0.0, "success": 0.0, "review_rate": 0.0, "escape_rate": 0.0}
    for seg, (first, retry) in policy.items():
        r = segment(cfg, t, seg, first, retry)
        w = cfg["segments"][seg]["share"]
        for k in tot:
            tot[k] += w * r[k]
    return {"cpso": tot["cost"] / tot["success"], "monthly_cost": tot["cost"] * n,
            "model_monthly": tot["model"] * n, "review_rate": tot["review_rate"],
            "escape_rate": tot["escape_rate"], "successes": tot["success"] * n}


def escape_tolerance(cfg, t, cheap, base="claude-haiku-4-5"):
    """Formula 25.1: largest escape-rate increase (absolute) the model saving can absorb."""
    dc = attempt_cost(cfg, t, base) - attempt_cost(cfg, t, cheap)
    return {"saving_per_attempt": dc, "max_escape_increase": dc / cfg["rework_cost"],
            "max_review_increase": dc / cfg["review_cost"]}


def router_breakeven(fee_per_request, c_hi, c_lo):
    """Formula 25.2: share of requests a router must move to the cheaper model to pay its fee."""
    return fee_per_request / (c_hi - c_lo)


def assistant_router(t):
    """Bedrock Intelligent Prompt Routing on the policy assistant (Nova Lite / Nova Pro family)."""
    fee = t.unit("AmazonBedrock", "USE1-Prompt-Routing-requests")
    c = {m: 3000 * t.unit("AmazonBedrock", f"USE1-{m}-input-tokens") + 300 * t.unit("AmazonBedrock", f"USE1-{m}-output-tokens")
         for m in ("NovaLite", "NovaPro")}
    return {"fee": fee, "nova_lite": c["NovaLite"], "nova_pro": c["NovaPro"],
            "breakeven_share_from_pro": router_breakeven(fee, c["NovaPro"], c["NovaLite"])}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    cfg, t = load(), Tiers(BATCH4)
    res = {name: evaluate(cfg, t, p) for name, p in POLICIES.items()}
    base = res["A all Haiku 4.5 (baseline)"]
    tol = escape_tolerance(cfg, t, "claude-haiku-5-5")
    ipr = assistant_router(t)
    if a.json:
        print(json.dumps({"policies": res, "haiku55_tolerance": tol, "assistant_router": ipr}, indent=2))
        return res
    print("Prices: batch4 snapshot, us-east-1, 2026-12-10. Quality [ILLUSTRATIVE]. 1.2M invoices/month.\n")
    print(f"{'policy':<40}{'model $/mo':>11}{'review':>8}{'escape':>8}{'CPSO':>8}{'vs A $/mo':>11}")
    for name, r in res.items():
        print(f"{name:<40}{r['model_monthly']:>11,.0f}{r['review_rate']:>8.4f}{r['escape_rate']:>8.4f}"
              f"{r['cpso']:>8.4f}{r['monthly_cost'] - base['monthly_cost']:>+11,.0f}")
    print(f"\nHaiku 5.5 saves ${tol['saving_per_attempt']:.5f}/attempt; it stays ahead only if escapes rise by"
          f" < {tol['max_escape_increase']:.5f} or reviews by < {tol['max_review_increase']:.5f} (Formula 25.1)")
    print(f"Prompt router fee ${ipr['fee']:.4f}/request vs Nova Lite ${ipr['nova_lite']:.6f}, Nova Pro ${ipr['nova_pro']:.6f}:"
          f" must move > {ipr['breakeven_share_from_pro']:.0%} of Pro requests to Lite (Formula 25.2)")
    return res


if __name__ == "__main__":
    main()
