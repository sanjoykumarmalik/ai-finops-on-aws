#!/usr/bin/env python3
"""Realized return of a model version, when to retrain, and what a production canary costs.
Chapter 23.

Realized ROI of version v over its live months (Formula 23.1):
  gain   = sum over months of (CPSO_before - CPSO_v) x successful outcomes
  cost   = training + evaluation runs + storage + engineering + canary exposure
  ROI    = (gain - cost) / cost
Retrain interval with linear quality decay (Formula 23.2, the replacement rule):
  first pass falls g points a month; a first-pass failure costs c_fail (retry + share of review);
  average monthly cost of an interval T = K/T + V*c_fail*g*T/2   ->   T* = sqrt(2K / (V*c_fail*g))
Measured trigger (Formula 23.3): retrain when the cumulative loss since the last retrain,
  sum_m V*c_fail*(fp_0 - fp_m), reaches K. For linear decay it fires near T*.
Canary exposure (Formula 23.4): share s of traffic on a candidate whose escape rate may be worse
  by delta costs at most V*s*delta*rework per month while it runs.

Inputs [ILLUSTRATIVE] except prices inherited from Chapters 18, 19 and 22. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math

C_FAIL = 1.5114        # Chapter 18: retry (USD 0.0114) + 50% x USD 3.00 review, per first-pass failure
RETRAIN_K = 560 + 40 * 120 + 907   # Chapter 19 training + 40 engineering hours + Chapter 22 evaluation run


def realized_roi(monthly, costs):
    """monthly: list of {"cpso_before", "cpso_after", "successes"}; costs: dict of USD."""
    gain = sum((m["cpso_before"] - m["cpso_after"]) * m["successes"] for m in monthly)
    cost = sum(costs.values())
    return {"gain_usd": gain, "cost_usd": cost, "net_usd": gain - cost, "roi": (gain - cost) / cost,
            "payback_month": next((i + 1 for i in range(len(monthly))
                                   if sum((m["cpso_before"] - m["cpso_after"]) * m["successes"]
                                          for m in monthly[:i + 1]) >= cost), None)}


def optimal_interval(volume, g_points, k=RETRAIN_K, c_fail=C_FAIL):
    slope = volume * c_fail * g_points / 100          # USD of extra failures per month, per month since retrain
    t_star = math.sqrt(2 * k / slope)
    avg = lambda t: k / t + slope * t / 2  # noqa: E731
    return {"t_star_months": t_star, "avg_cost_at_t_star": avg(t_star), "avg_cost_6": avg(6), "avg_cost_12": avg(12)}


def trigger(volume, fp_series, k=RETRAIN_K, c_fail=C_FAIL):
    """fp_series: measured first pass per month after a retrain, month 0 first. Returns the month
    in which cumulative loss reaches K, or None."""
    fp0, cum = fp_series[0], 0.0
    for m, fp in enumerate(fp_series[1:], start=1):
        cum += volume * c_fail * max(0.0, fp0 - fp)
        if cum >= k:
            return {"retrain_after_month": m, "cumulative_loss_usd": cum}
    return {"retrain_after_month": None, "cumulative_loss_usd": cum}


def canary_exposure(volume, share, delta_escape, rework=30.0):
    return volume * share * delta_escape * rework


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--volume", type=float, default=1_200_000)
    ap.add_argument("--decay", type=float, default=0.05, help="first-pass points lost per month")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    # FT Nova Lite v1: measured CPSO by month after a 5% canary month (Query 23.1 output, simulated)
    months = [{"cpso_before": 0.1721, "cpso_after": 0.1652, "successes": 1_195_700},
              {"cpso_before": 0.1721, "cpso_after": 0.1655, "successes": 1_195_600},
              {"cpso_before": 0.1721, "cpso_after": 0.1661, "successes": 1_195_400},
              {"cpso_before": 0.1721, "cpso_after": 0.1668, "successes": 1_195_200}]
    costs = {"training": 560, "evaluation": 2 * 907, "storage": 1.95 * 2 * 4, "engineering": 120 * 120,
             "canary": canary_exposure(a.volume, 0.05, 0.001)}
    roi = realized_roi(months, costs)
    opt = optimal_interval(a.volume, a.decay)
    fp = [0.958 - a.decay / 100 * m for m in range(13)]
    trig = trigger(a.volume, fp)
    out = {"roi": roi, "costs": costs, "interval": opt, "trigger": trig, "retrain_k": RETRAIN_K}
    if a.json:
        print(json.dumps(out, indent=2))
        return out
    print("Realized ROI, FT Nova Lite v1, first 4 live months [SIMULATED measurements]")
    for k, v in costs.items():
        print(f"  cost {k:<12}{v:>10,.0f}")
    print(f"  gain {roi['gain_usd']:,.0f}; net {roi['net_usd']:,.0f}; ROI {roi['roi']:.1f}x; payback month {roi['payback_month']}")
    print(f"\nRetrain cost K = ${RETRAIN_K:,}; decay {a.decay} first-pass points/month; c_fail ${C_FAIL}")
    print(f"  T* = {opt['t_star_months']:.1f} months; avg monthly cost at T* ${opt['avg_cost_at_t_star']:,.0f}, "
          f"at 6 months ${opt['avg_cost_6']:,.0f}, at 12 months ${opt['avg_cost_12']:,.0f}")
    print(f"  measured trigger fires after month {trig['retrain_after_month']} "
          f"(cumulative loss ${trig['cumulative_loss_usd']:,.0f})")
    print(f"\nCanary exposure, 5% share, escape +0.1pt: ${canary_exposure(a.volume, 0.05, 0.001):,.0f}/month "
          f"vs offline gold-label evaluation $141,629 (Chapter 22)")
    return out


if __name__ == "__main__":
    main()
