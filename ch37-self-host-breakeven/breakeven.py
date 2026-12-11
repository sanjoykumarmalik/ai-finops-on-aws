#!/usr/bin/env python3
"""Self-hosting versus Bedrock for the same open-weight model: the break-even volume. Chapter 37.

Model: gpt-oss-20b, which Amazon Bedrock serves on demand and which can be self-hosted (vLLM on EKS).
Request profile: the assistant's answer step, 3,000 input and 300 output tokens (Chapter 24).

  Bedrock      V x (3,000 x input price + 300 x output price)                       [MEASURED prices]
  self-host    sum over the 730 hours of max(floor, ceil(load_h / usable capacity)) x instance price
               + fixed monthly cost (people, observability, evaluation, image and model upgrades)
  capacity     1 / (input / prefill tok/s + output / decode tok/s) requests per second per GPU at the SLO,
               used up to TARGET_UTIL                                               [ILLUSTRATIVE]

Formula 37.1: V* = fixed / (Bedrock cost per request - marginal self-host cost per request); no break-even
exists when the marginal self-host cost is not below Bedrock's price.
Prices: batch5 snapshot (Bedrock offer 20261204184017; EC2 20261209231659; Compute SP 20261209234244).
Throughput, labor and overheads are [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
import companyasaasprod_traffic as lt  # noqa: E402
from tiered_prices import BATCH5, Tiers  # noqa: E402

IN_TOK, OUT_TOK = 3000, 300
INSTANCE = "g6e.xlarge"                      # 1 x L40S 48 GB: room for the weights and a large KV cache
PREFILL_TPS, DECODE_TPS = 12_000, 1_800      # per GPU at the SLO (TTFT <= 1 s, >= 30 tok/s per stream)
TARGET_UTIL = 0.70
FLOOR = 2                                    # two Availability Zones (Chapter 35)
FIXED = {"platform engineer, 0.25 FTE": 4_000, "observability and logs": 150,
         "evaluation runs on upgrades": 300, "image, model storage, registry": 50}     # USD/month


def bedrock_per_request(t, tier=""):
    return (IN_TOK * t.unit("AmazonBedrock", f"USE1-gpt-oss-20b-input-tokens{tier}")
            + OUT_TOK * t.unit("AmazonBedrock", f"USE1-gpt-oss-20b-output-tokens{tier}"))


def capacity_rps(cached_share=0.0, speed=1.0):
    """Requests per second per GPU. cached_share: input tokens served from the self-hosted prefix cache
    (vLLM automatic prefix caching) and not recomputed. speed: tuning multiplier on both phases."""
    return speed / (IN_TOK * (1 - cached_share) / PREFILL_TPS + OUT_TOK / DECODE_TPS)


def self_host(t, monthly_requests, commit=None, labor=True, shape=None, cached_share=0.0, speed=1.0, commit_all=False):
    """Monthly cost. commit: Compute SP plan name applied to the FLOOR instances (Chapter 36 rule), or to
    every instance-hour if commit_all (an upper bound on what commitments can do)."""
    shape = shape or lt.hourly_shape()
    od = t.unit("AmazonEC2", f"BoxUsage:{INSTANCE}")
    sp = od if commit is None else t.savings_plan("AWSComputeSavingsPlan", commit, f"BoxUsage:{INSTANCE}")
    usable = capacity_rps(cached_share, speed) * TARGET_UTIL
    compute, inst_hours = 0.0, 0
    for x in shape:
        lam = monthly_requests * x / lt.HOURS / 3600
        n = max(FLOOR, math.ceil(lam / usable))
        inst_hours += n
        compute += FLOOR * sp + (n - FLOOR) * (sp if commit_all else od)
    fixed = sum(FIXED.values()) if labor else 0.0
    return {"usd": compute + fixed, "compute": compute, "fixed": fixed, "instance_hours": inst_hours,
            "mean_util": monthly_requests / 3600 / (inst_hours * capacity_rps(cached_share, speed))}


def marginal_per_request(t, cached_share=0.0, speed=1.0, rate=None):
    """Cost of one more request once the fleet is above its floor (perfect hourly scaling)."""
    rate = rate or t.unit("AmazonEC2", f"BoxUsage:{INSTANCE}")
    return rate / (capacity_rps(cached_share, speed) * TARGET_UTIL * 3600)


def breakeven(t, commit=None, labor=True, tier="", lo=1e5, hi=5e10, **kw):
    """Smallest monthly volume at which self-hosting costs no more than Bedrock, or None."""
    b = bedrock_per_request(t, tier)
    if self_host(t, hi, commit, labor, **kw)["usd"] > hi * b:
        return None
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        if self_host(t, mid, commit, labor, **kw)["usd"] <= mid * b:
            hi = mid
        else:
            lo = mid
    return hi


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t = Tiers(BATCH5)
    b, bf = bedrock_per_request(t), bedrock_per_request(t, "-flex")
    sp3 = "3 year No Upfront Compute Savings Plan"
    rows = {
        "hardware only, on-demand": breakeven(t, labor=False),
        "hardware only, floor on 3y Compute SP": breakeven(t, commit=sp3, labor=False),
        "fully loaded, on-demand": breakeven(t),
        "fully loaded, floor on 3y Compute SP": breakeven(t, commit=sp3),
        "fully loaded vs Bedrock Flex tier": breakeven(t, tier="-flex"),
        "fully loaded, 2/3 of input prefix-cached": breakeven(t, cached_share=2 / 3),
        "fully loaded, cached + all hours on 3y SP": breakeven(t, commit=sp3, cached_share=2 / 3, commit_all=True),
        "fully loaded, cached + 3y SP + 1.5x tuning": breakeven(t, commit=sp3, cached_share=2 / 3, commit_all=True, speed=1.5),
    }
    today = 180_000
    out = {"bedrock_per_request": b, "bedrock_flex_per_request": bf, "capacity_rps": capacity_rps(),
           "marginal_self_per_request": marginal_per_request(t), "breakeven": rows,
           "today_bedrock": today * b, "today_self": self_host(t, today)["usd"]}
    if a.json:
        print(json.dumps(out, indent=2))
        return out
    print(f"gpt-oss-20b, {IN_TOK:,} in / {OUT_TOK} out per request; us-east-1 2026-12-10. Throughput and labor [ILLUSTRATIVE].")
    print(f"  Bedrock on-demand ${b * 1000:.3f} per 1K requests (Flex ${bf * 1000:.3f}); self-host marginal "
          f"${marginal_per_request(t) * 1000:.3f} per 1K on {INSTANCE} at {TARGET_UTIL:.0%} of {capacity_rps():.2f} req/s")
    print(f"  Today ({today:,} requests/month): Bedrock ${today * b:,.0f}, self-host ${out['today_self']:,.0f}\n")
    print("  Break-even monthly volume (Formula 37.1):")
    for k, v in rows.items():
        print(f"    {k:<46}{'no break-even' if v is None else f'{v / 1e6:,.1f}M requests ({v / today:,.0f}x today)'}")
    return out


if __name__ == "__main__":
    main()
