#!/usr/bin/env python3
"""Geographic versus global inference for each CompanyASaaSProd tenant. Chapter 29.

Global cross-Region inference is priced about 10% below geographic, at the source Region's rates, and
may process a request in any supported commercial Region. Per tenant, using the contract's allowed
scopes (residency.yaml):

  saving of global = attempts x (geo attempt cost - global attempt cost)                (Formula 29.1)
  net of cache risk = saving - extra cache writes if cross-Region routing lowers the hit rate of the
                      tenant's cached prefix (Chapter 27)                                   (Formula 29.2)

The cache effect is a sensitivity, not a measured fact: the User Guide says only that cross-Region
inference "may lead to increased cache writes" at times of high demand.
Prices: batch4 snapshot, us-east-1, 2026-12-10 [MEASURED]. Contract terms, volumes: [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import argparse
import json
import pathlib
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch27-prompt-caching")]
import cache_planner as cpl  # noqa: E402
from tiered_prices import BATCH4, Tiers  # noqa: E402

FM, M = "AmazonBedrockFoundationModels", "Claude Haiku 4.5"
UT = {"geographic": ("USE1-MP:USE1_InputTokenCount-Units", "USE1-MP:USE1_OutputTokenCount-Units"),
      "global": ("USE1-MP:USE1_InputTokenCount_Global-Units", "USE1-MP:USE1_OutputTokenCount_Global-Units")}
CACHE_UT = {"geographic": {"read": "USE1-MP:USE1_CacheReadInputTokenCount-Units",
                           "write_5m": "USE1-MP:USE1_CacheWriteInputTokenCount-Units",
                           "write_1h": "USE1-MP:USE1_CacheWrite1hInputTokenCount-Units",
                           "input": "USE1-MP:USE1_InputTokenCount-Units"},
            "global": {"read": "USE1-MP:USE1_CacheReadInputTokenCount_Global-Units",
                       "write_5m": "USE1-MP:USE1_CacheWriteInputTokenCount_Global-Units",
                       "write_1h": "USE1-MP:USE1_CacheWrite1hInputTokenCount_Global-Units",
                       "input": "USE1-MP:USE1_InputTokenCount_Global-Units"}}
DOC_IN, OUT, ATTEMPTS = 3610, 800, 1.0195
PREFIX = cpl.SHARED_PREFIX + cpl.TENANT_CONTEXT


def load(path=HERE / "residency.yaml"):
    return yaml.safe_load(pathlib.Path(path).read_text())


def scope_cost(t, scope, invoices, affinity):
    """Monthly extraction cost of one tenant in one scope, with Chapter 27's tenant-context caching."""
    pi, po = (t.unit(FM, u, M) for u in UT[scope])
    p = {k: t.unit(FM, v, M) for k, v in CACHE_UT[scope].items()}
    plan = cpl.tenant_plan(p, invoices, affinity=affinity)
    return invoices * ATTEMPTS * (DOC_IN * pi + OUT * po) + plan["options"][plan["choice"]]


def tenant_rows(t, cfg, geo_affinity=0.9, global_affinity=0.9):
    rows = {}
    for tid, c in cfg["tenants"].items():
        vols = cpl.long_tail().values() if tid == "t-longtail" else [c["invoices"]]
        geo = sum(scope_cost(t, "geographic", v, geo_affinity) for v in vols)
        glo = sum(scope_cost(t, "global", v, global_affinity) for v in vols)
        allowed = cfg.get("proposed", {}).get(tid, c["allowed_scopes"])
        rows[tid] = {"geographic": geo, "global": glo, "allowed_now": c["allowed_scopes"], "allowed_proposed": allowed,
                     "saving_if_global": geo - glo}
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t, cfg = Tiers(BATCH4), load()
    base = tenant_rows(t, cfg)
    risk = tenant_rows(t, cfg, global_affinity=0.7)
    if a.json:
        print(json.dumps({"base": base, "global_affinity_0_7": risk}, indent=2))
        return base
    print("Claude Haiku 4.5 extraction incl. Chapter 27 tenant-context caching; us-east-1 source, 2026-12-10.\n")
    print(f"{'tenant':<12}{'geographic':>12}{'global':>10}{'saving':>9}{'saving if global cache affinity 0.7':>38}  allowed now -> proposed")
    for tid, r in base.items():
        print(f"{tid:<12}{r['geographic']:>12,.0f}{r['global']:>10,.0f}{r['saving_if_global']:>9,.0f}"
              f"{risk[tid]['saving_if_global']:>38,.0f}  {'/'.join(r['allowed_now'])} -> {'/'.join(r['allowed_proposed'])}")
    prop = [k for k, r in base.items() if "global" in r["allowed_proposed"]]
    def usd(x):
        return f"-${-x:,.0f}" if x < 0 else f"${x:,.0f}"
    print(f"\nDPA v4 for {', '.join(prop)}: {usd(sum(base[k]['saving_if_global'] for k in prop))}/month at equal cache "
          f"affinity; {usd(sum(risk[k]['saving_if_global'] for k in prop))}/month if global routing cuts affinity to 0.7")
    return base


if __name__ == "__main__":
    main()
