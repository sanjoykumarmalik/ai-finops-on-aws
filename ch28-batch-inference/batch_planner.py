#!/usr/bin/env python3
"""Economics of moving a CompanyASaaSProd workload to Bedrock batch inference. Chapter 28.

Batch has no completion guarantee, so a deadline-bound workload needs a fallback: at a fixed time
before the deadline, stop the job and send every unfinished record on demand.

  Formula 28.1  expected cost = N x [(1 - f) x c_batch + f x c_on_demand] + f x N x c_wasted
                  f = share of records not finished by the fallback time [measure it per model]
                  c_wasted = 0 unless unfinished records were partly processed and billed
                  (the User Guide does not say; assume 0 and check the bill on your first stop)
  Formula 28.2  batch versus on-demand with prompt caching, for a prefix-heavy prompt:
                  batch:     (P + D) x p_in/2 + O x p_out/2            (batch does not cache)
                  on-demand: P x (h x r_read + (1-h) x r_write) + D x p_in + O x p_out
                  P = cacheable prefix, D = document tokens, O = output tokens

Prices: batch4 snapshot, us-east-1, 2026-12-10 [MEASURED]. Volumes, fallback shares, hit rates:
[ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch27-prompt-caching")]
import companyasaasprod_traffic as lt  # noqa: E402
from tiered_prices import BATCH4, Tiers  # noqa: E402

FM, M = "AmazonBedrockFoundationModels", "Claude Haiku 4.5"
UT = {"in": "USE1-MP:USE1_InputTokenCount-Units", "out": "USE1-MP:USE1_OutputTokenCount-Units",
      "in_batch": "USE1-MP:USE1_InputTokenCount_Batch-Units", "out_batch": "USE1-MP:USE1_OutputTokenCount_Batch-Units",
      "read": "USE1-MP:USE1_CacheReadInputTokenCount-Units", "write_1h": "USE1-MP:USE1_CacheWrite1hInputTokenCount-Units",
      "write_5m": "USE1-MP:USE1_CacheWriteInputTokenCount-Units"}
IN, OUT = 4610, 800


def prices(t):
    return {k: t.unit(FM, v, M) for k, v in UT.items()}


def per_record(p, tin=IN, tout=OUT):
    return {"batch": tin * p["in_batch"] + tout * p["out_batch"], "on_demand": tin * p["in"] + tout * p["out"]}


def expected_cost(n, c, f, c_wasted=0.0):
    """Formula 28.1."""
    return n * ((1 - f) * c["batch"] + f * c["on_demand"]) + f * n * c_wasted


def weekend_plan(t, fallback_shares=(0.0, 0.05, 0.2, 1.0)):
    p = prices(t)
    c = per_record(p)
    n = lt.CLASSES["extraction-weekend"]["requests"]
    od = n * c["on_demand"]
    return {"records_month": n, "records_weekend": n / (lt.HOURS / 168), "on_demand": od,
            "by_fallback": {f: expected_cost(n, c, f) for f in fallback_shares}}


def split_jobs(n_records, min_records, max_records):
    """Records per job within the account's quotas. Below the minimum, batch is not possible."""
    if n_records < min_records:
        return []
    k = math.ceil(n_records / max_records)
    base, extra = divmod(n_records, k)
    return [base + (1 if i < extra else 0) for i in range(k)]


def cache_vs_batch(t, prefix, doc, out, hit, ttl="1h"):
    """Formula 28.2 per record."""
    p = prices(t)
    batch = (prefix + doc) * p["in_batch"] + out * p["out_batch"]
    od = prefix * (hit * p["read"] + (1 - hit) * p[f"write_{ttl}"]) + doc * p["in"] + out * p["out"]
    return {"batch": batch, "on_demand_cached": od}


def crossover_prefix(t, doc, out, hit, ttl="5m"):
    """Prefix length above which on-demand with caching beats batch (Formula 28.2 set equal)."""
    p = prices(t)
    cached = hit * p["read"] + (1 - hit) * p[f"write_{ttl}"]
    gap = p["in_batch"] - cached            # per prefix token, batch costs this much more
    if gap <= 0:
        return math.inf
    return (doc * (p["in"] - p["in_batch"]) + out * (p["out"] - p["out_batch"])) / gap


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t = Tiers(BATCH4)
    w = weekend_plan(t)
    import cache_planner as cpl
    weekend_shape = [s if (h // 24) % 7 >= 5 else 0.0 for h, s in enumerate(lt.hourly_shape())]
    cvb = {}
    for name, vol in (("t-companyc", 250_000), ("t-lt010", 4_872)):
        wk = vol * lt.weekend_share()
        h = cpl.hit_rate(wk * lt.HOURS / sum(1 for s in weekend_shape if s), "1h", shape=[s or 1e-9 for s in weekend_shape])
        cvb[name] = {"weekend_hit_1h": h, **cache_vs_batch(t, 6200, 3610, 800, h)}
    if a.json:
        print(json.dumps({"weekend": w, "cache_vs_batch": cvb}, indent=2))
        return w
    print("Claude Haiku 4.5, us-east-1, 2026-12-10. Volumes and fallback shares [ILLUSTRATIVE].\n")
    print(f"Weekend Standard-plan extraction: {w['records_month']:,.0f} records/month "
          f"(~{w['records_weekend']:,.0f} per weekend); all on demand ${w['on_demand']:,.0f}/month")
    for f, v in w["by_fallback"].items():
        print(f"  fallback share {f:>4.0%}: ${v:>7,.0f}/month  (saving ${w['on_demand'] - v:,.0f})")
    print("\nWith Chapter 27's 6,200-token tenant prefix, per record (Formula 28.2):")
    for k, v in cvb.items():
        print(f"  {k:<8} weekend 1h hit {v['weekend_hit_1h']:.0%}: batch ${v['batch']:.5f}, "
              f"on-demand cached ${v['on_demand_cached']:.5f}")
    x = crossover_prefix(t, 3610, 800, 0.9, "5m")
    print(f"\nOn-demand with caching beats batch only when the cached prefix exceeds {x:,.0f} tokens "
          f"(3,610 document + 800 output tokens, 90% hits, 5-minute TTL)")
    return w


if __name__ == "__main__":
    main()
