#!/usr/bin/env python3
"""What minimum capacity does the SLO require? Chapter 35.

Three things can set a floor, and the largest wins:
  queueing      Erlang C: the fewest servers c with P(wait > SLO - service time) <= 1% at each hour's load
  availability  survive the loss of one instance (2 in two Availability Zones), when the SLO cannot absorb
                the time to replace a lost instance
  cold start    scale to zero is allowed only when cold-start time + service time fits the SLO, or the
                requests that hit a cold start are allowed to fail

Formula 35.2 (scale to zero with Poisson arrivals at rate lam and a scale-in cooldown c): the share of hours
spent at zero is exp(-lam x c); cold starts per hour are lam x exp(-lam x c); each cold start fails the first
request (SageMaker AI inference components) and delays the rest for the start time.
Prices: batch5 snapshot [MEASURED]. Traffic shape: Chapter 24. Start times, failure rates: [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch33-gpu-utilization")]
import gpu_util as gu  # noqa: E402
import companyasaasprod_traffic as lt  # noqa: E402
from tiered_prices import BATCH5, Tiers  # noqa: E402

NODE = "g6.2xlarge"                    # Chapter 34's serving node, one copy of each pod per node
NODE_START_MIN = 8.0                   # Karpenter launch + image pull + model load [ILLUSTRATIVE]
NODE_FAILURES_PER_YEAR = 0.5           # unplanned replacements per node per year [ILLUSTRATIVE]
BUSINESS = range(7, 20)                # weekday 07:00-19:59 US Eastern: the assistant's working day


def erlang_c(c, a):
    """Probability an arrival waits, M/M/c with offered load a = lam / mu (Erlangs)."""
    if a >= c:
        return 1.0
    s = sum(a ** k / math.factorial(k) for k in range(c))
    top = a ** c / math.factorial(c) * c / (c - a)
    return top / (s + top)


def servers_for_slo(lam, mu, slo_s, p=0.01):
    """Fewest servers with P(wait > slo - 1/mu) <= p."""
    budget = max(0.0, slo_s - 1 / mu)
    c = 1
    while True:
        a = lam / mu
        if a < c and erlang_c(c, a) * math.exp(-(c * mu - lam) * budget) <= p:
            return c
        c += 1


def hourly_rates(service):
    shape = lt.hourly_shape()
    monthly = gu.PODS[service]["monthly"]
    return [monthly * x / lt.HOURS / 3600 for x in shape]


def queueing_floor(service):
    pod = gu.PODS[service]
    mu = gu.capacity_per_gpu(pod, pod["best"])
    return max(servers_for_slo(lam, mu, pod["slo_ms"] / 1000) for lam in hourly_rates(service))


def is_business(h):
    day, hod = divmod(h, 24)
    return day % 7 < 5 and hod in BUSINESS


def zero_share(lam_per_min, cooldown_min):
    return math.exp(-lam_per_min * cooldown_min)


def policies(t=None):
    t = t or Tiers(BATCH5)
    price = t.unit("AmazonEC2", f"BoxUsage:{NODE}")
    rr = hourly_rates("reranker")
    business_h = sum(1 for h in range(lt.HOURS) if is_business(h))
    off_h = lt.HOURS - business_h
    off_questions = sum(r * 3600 for h, r in enumerate(rr) if not is_business(h))
    # P2: one node off-hours. A node failure off-hours stops the reranker until a replacement starts.
    failures_off = NODE_FAILURES_PER_YEAR / 12 * off_h / lt.HOURS
    missed_p2 = failures_off * NODE_START_MIN * 60 * off_questions / (off_h * 3600)
    # P3: zero nodes off-hours, scale out on the first request, scale in after a 15-minute cooldown.
    off_lam_min = off_questions / (off_h * 60)
    zs = zero_share(off_lam_min, 15)
    wakes = off_h * 60 * off_lam_min * zs
    p3_hours = 2 * business_h + off_h * (1 - zs)
    missed_p3 = wakes * (1 + off_lam_min * NODE_START_MIN)
    return {
        "price": price, "business_hours": business_h, "off_hours": off_h, "off_questions": off_questions,
        "P1 2 nodes always": {"usd": 2 * lt.HOURS * price, "missed_slo_per_month": 0.0},
        "P2 2 nodes business hours, 1 off-hours": {"usd": (2 * business_h + off_h) * price, "missed_slo_per_month": missed_p2},
        "P3 2 nodes business hours, 0 off-hours": {"usd": p3_hours * price, "missed_slo_per_month": missed_p3,
                                                   "zero_share": zs, "off_lam_per_min": off_lam_min},
    }


def sparse_ic(t, requests_per_hour, cooldown_min=15, start_min=6, instance="ml.g6.xlarge", hours=lt.HOURS):
    """A SageMaker AI inference component that may scale to zero (Formula 35.2). The instance is billed
    while it starts, so each wake adds start_min of billing."""
    price = t.unit("AmazonSageMaker", f"USE1-Host:{instance}")
    lam = requests_per_hour / 60
    zs = zero_share(lam, cooldown_min)
    wakes = hours * 60 * lam * zs
    up_hours = hours * (1 - zs) + wakes * start_min / 60
    failed = wakes * (1 + lam * start_min)          # the first request fails; the rest fail until it starts
    return {"always_on_usd": hours * price, "scale_to_zero_usd": min(hours, up_hours) * price, "zero_share": zs,
            "wakes": wakes, "failed_requests": failed, "requests": requests_per_hour * hours}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    floors = {s: queueing_floor(s) for s in ("doc-layout", "reranker")}
    p = policies()
    if a.json:
        print(json.dumps({"floors": floors, **{k: v for k, v in p.items()}}, indent=2))
        return floors, p
    print(f"Queueing floor at the busiest hour (Erlang C, P(miss SLO) <= 1%): "
          + ", ".join(f"{k} {v} GPU" for k, v in floors.items()))
    print(f"Availability floor: 2 nodes. Node {NODE} USD {p['price']}/h; business hours {p['business_hours']}, "
          f"off-hours {p['off_hours']} per month; {p['off_questions']:,.0f} assistant questions off-hours.\n")
    for k in ("P1 2 nodes always", "P2 2 nodes business hours, 1 off-hours", "P3 2 nodes business hours, 0 off-hours"):
        v = p[k]
        extra = f"  time at zero {v['zero_share']:.1e}" if "zero_share" in v else ""
        print(f"  {k:<42}${v['usd']:>8,.0f}/month  questions missing SLO {v['missed_slo_per_month']:>7.2f}/month{extra}")
    t = Tiers(BATCH5)
    print("\n  Formula 35.2 on one ml.g6.xlarge inference component (cooldown 15 min, start 6 min):")
    for rph in (60, 2, 0.1):
        r = sparse_ic(t, rph)
        print(f"    {rph:>5} requests/h: always on ${r['always_on_usd']:,.0f}, scale to zero ${r['scale_to_zero_usd']:,.0f}; "
              f"at zero {r['zero_share']:.0%}, {r['wakes']:,.0f} cold starts, "
              f"{r['failed_requests']:,.0f} of {r['requests']:,.0f} requests fail")
    return floors, p


if __name__ == "__main__":
    main()
