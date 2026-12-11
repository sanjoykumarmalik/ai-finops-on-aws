#!/usr/bin/env python3
"""Which prompt prefixes to cache, with which TTL, per CompanyASaaSProd tenant. Chapter 27.

Expected hit rate of a prefix that a tenant sends at lam requests per minute (Poisson arrivals; the
TTL resets on every hit; a hit also needs the request to reach the server that holds the entry):

  h = a x (1 - exp(-lam x ttl))                     averaged over the month's hours, by request
                                                      a = server affinity, calibrated from a
                                                          high-volume prefix's measured read share
  cost per request of a P-token prefix                                          (Formula 27.1)
     uncached:  P x p_in
     cached:    P x (h x r_read + (1 - h) x r_write(ttl))
  break-even hit rate  h* = (r_write - p_in) / (r_write - r_read)               (Formula 27.2)

Claude Haiku 4.5 needs at least 4,096 tokens per cache checkpoint, counted cumulatively across
tools, system and messages. CompanyASaaSProd's shared prefix (instructions + schema, 1,000 tokens) is too
short alone, so the checkpoint sits after the tenant context block and each tenant has its own entry.

Prices: batch4 snapshot, us-east-1, 2026-12-10 [MEASURED]. Volumes, context size, affinity:
[ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
import companyasaasprod_traffic as lt  # noqa: E402
from tiered_prices import BATCH4, Tiers  # noqa: E402

FM, M = "AmazonBedrockFoundationModels", "Claude Haiku 4.5"
UT = {"input": "USE1-MP:USE1_InputTokenCount-Units", "read": "USE1-MP:USE1_CacheReadInputTokenCount-Units",
      "write_5m": "USE1-MP:USE1_CacheWriteInputTokenCount-Units",
      "write_1h": "USE1-MP:USE1_CacheWrite1hInputTokenCount-Units"}
TTL_MIN = {"5m": 5, "1h": 60}
SHARED_PREFIX = 1000          # instructions + schema (Chapter 26)
TENANT_CONTEXT = 5200         # supplier aliases + chart-of-accounts excerpt for GL hints [ILLUSTRATIVE]
MIN_CHECKPOINT = 4096         # Claude Haiku 4.5
ATTEMPTS = 1.0195
AFFINITY = 0.90
NAMED = {"t-companyb": 600_000, "t-companyc": 250_000, "t-companyd": 50_000}


def prices(t):
    return {k: t.unit(FM, v, M) for k, v in UT.items()}


def long_tail(total=300_000, n=412, s=1.1, offset=5):
    w = [1 / (i + offset) ** s for i in range(n)]
    k = total / sum(w)
    return {f"t-lt{i:03d}": k * x for i, x in enumerate(w)}


def hit_rate(invoices_month, ttl, affinity=AFFINITY, shape=None):
    shape = shape or lt.hourly_shape()
    per_min = invoices_month * ATTEMPTS / lt.HOURS / 60
    num = sum(s * (1 - math.exp(-per_min * s * TTL_MIN[ttl])) for s in shape)
    return affinity * num / sum(shape)


def breakeven(p, ttl):
    """Formula 27.2."""
    w = p[f"write_{ttl}"]
    return (w - p["input"]) / (w - p["read"])


def tenant_plan(p, invoices_month, prefix=SHARED_PREFIX + TENANT_CONTEXT, affinity=AFFINITY):
    reqs = invoices_month * ATTEMPTS
    opts = {"uncached": reqs * prefix * p["input"]}
    hits = {}
    for ttl in TTL_MIN:
        h = hit_rate(invoices_month, ttl, affinity)
        hits[ttl] = h
        opts[f"cache {ttl}"] = reqs * prefix * (h * p["read"] + (1 - h) * p[f"write_{ttl}"])
    choice = min(opts, key=opts.get)
    return {"invoices": invoices_month, "hit_5m": hits["5m"], "hit_1h": hits["1h"], "options": opts, "choice": choice}


def plan(t, affinity=AFFINITY):
    p = prices(t)
    rows = {tid: tenant_plan(p, v, affinity=affinity) for tid, v in {**NAMED, **long_tail()}.items()}
    tot = {"uncached": sum(r["options"]["uncached"] for r in rows.values()),
           "chosen": sum(r["options"][r["choice"]] for r in rows.values())}
    return p, rows, tot


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--affinity", type=float, default=AFFINITY)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t = Tiers(BATCH4)
    p, rows, tot = plan(t, a.affinity)
    if a.json:
        print(json.dumps({"rows": rows, "totals": tot}, indent=2))
        return rows
    print(f"Claude Haiku 4.5 per 1M tokens: input {p['input'] * 1e6:.3f}, cache write 5m {p['write_5m'] * 1e6:.3f}, "
          f"1h {p['write_1h'] * 1e6:.3f}, read {p['read'] * 1e6:.3f}")
    print(f"Break-even hit rate (Formula 27.2): 5m {breakeven(p, '5m'):.1%}, 1h {breakeven(p, '1h'):.1%}; "
          f"affinity {a.affinity}; prefix {SHARED_PREFIX + TENANT_CONTEXT} tokens\n")
    print(f"{'tenant':<12}{'invoices':>10}{'hit 5m':>8}{'hit 1h':>8}{'uncached':>10}{'5m':>9}{'1h':>9}  choice")
    for tid in list(NAMED) + ["t-lt000", "t-lt010", "t-lt100", "t-lt411"]:
        r = rows[tid]
        o = r["options"]
        print(f"{tid:<12}{r['invoices']:>10,.0f}{r['hit_5m']:>8.1%}{r['hit_1h']:>8.1%}{o['uncached']:>10,.0f}"
              f"{o['cache 5m']:>9,.0f}{o['cache 1h']:>9,.0f}  {r['choice']}")
    lt_rows = [r for k, r in rows.items() if k.startswith("t-lt")]
    by = {}
    for r in lt_rows:
        by[r["choice"]] = by.get(r["choice"], 0) + 1
    print(f"long tail: {len(lt_rows)} tenants -> " + ", ".join(f"{v} {k}" for k, v in sorted(by.items())))
    print(f"\nTenant-context prefix, all tenants: uncached ${tot['uncached']:,.0f}/month; "
          f"chosen ${tot['chosen']:,.0f}/month ({1 - tot['chosen'] / tot['uncached']:.0%} lower)")
    return rows


if __name__ == "__main__":
    main()
