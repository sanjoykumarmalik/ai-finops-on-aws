#!/usr/bin/env python3
"""Monthly cost of each CompanyASaaSProd request class under every Bedrock pricing mode its model
offers, and the cheapest mode that meets its latency tolerance. Chapter 24.

Modes priced from the Price List (batch4 snapshot, us-east-1, 2026-12-10) [MEASURED]:
  standard   on-demand, geographic (us.) profile, billed at the Regional rate
  global     on-demand, global. profile, ~10% below geographic
  batch      Bedrock batch inference, 50% of standard; results within hours, not minutes
  flex       50% of standard, may be slower; only models that list -flex usage types
  priority   175% of standard; only models that list -priority usage types
  reserved   per 1K tokens-per-minute per hour, 1- or 3-month term; overflow goes to standard
  provisioned  Provisioned Throughput, per model unit per hour (throughput per unit is not published)

Reserved tier (Formula 24.1): reserving L input TPM for an hour costs L/1000 x r. The same hour,
fully used, would have cost L x 60 x p on demand. Reservation beats on-demand only in hours whose
load is at least r / (60,000 x p) of L: 100% for a 1-month term, 90% for a 3-month term.
Status: [TESTED-OFFLINE].
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
import companyasaasprod_traffic as lt  # noqa: E402
from tiered_prices import BATCH4, Tiers  # noqa: E402

FM, BR = "AmazonBedrockFoundationModels", "AmazonBedrock"
MODELS = {
    "claude-haiku-4-5": {"offer": FM, "name": "Claude Haiku 4.5",
                         "standard": ("USE1-MP:USE1_InputTokenCount-Units", "USE1-MP:USE1_OutputTokenCount-Units"),
                         "global": ("USE1-MP:USE1_InputTokenCount_Global-Units", "USE1-MP:USE1_OutputTokenCount_Global-Units"),
                         "batch": ("USE1-MP:USE1_InputTokenCount_Batch-Units", "USE1-MP:USE1_OutputTokenCount_Batch-Units"),
                         "reserved": {1: ("USE1-MP:USE1_Reserved_1Month_InputTPM_Geo-Units", "USE1-MP:USE1_Reserved_1Month_OutputTPM_Geo-Units"),
                                      3: ("USE1-MP:USE1_Reserved_3Month_InputTPM_Geo-Units", "USE1-MP:USE1_Reserved_3Month_OutputTPM_Geo-Units")}},
    "nova-lite": {"offer": BR, "name": None,
                  "standard": ("USE1-NovaLite-input-tokens", "USE1-NovaLite-output-tokens"),
                  "batch": ("USE1-NovaLite-input-tokens-batch", "USE1-NovaLite-output-tokens-batch"),
                  "provisioned": {"none": "USE1-NovaLite-ProvisionedThroughput-NoCommit-ModelUnits",
                                  "1m": "USE1-NovaLite-ProvisionedThroughput-1month-ModelUnits",
                                  "6m": "USE1-NovaLite-ProvisionedThroughput-6months-ModelUnits"}},
    "nova-2-lite": {"offer": BR, "name": None,
                    "standard": ("USE1-Nova2.0Lite-input-tokens", "USE1-Nova2.0Lite-output-tokens"),
                    "flex": ("USE1-Nova2.0Lite-input-tokens-flex", "USE1-Nova2.0Lite-output-tokens-flex"),
                    "priority": ("USE1-Nova2.0Lite-input-tokens-priority", "USE1-Nova2.0Lite-output-tokens-priority"),
                    "batch": ("USE1-Nova2.0Lite-input-tokens-batch", "USE1-Nova2.0Lite-output-tokens-batch")},
    "nova-micro": {"offer": BR, "name": None,
                   "standard": ("USE1-NovaMicro-input-tokens", "USE1-NovaMicro-output-tokens"),
                   "batch": ("USE1-NovaMicro-input-tokens-batch", "USE1-NovaMicro-output-tokens-batch")},
}
# which modes each latency tolerance can use. Batch jobs have no completion guarantee (Chapter 28),
# so only work whose deadline is a day or more away may use them.
ALLOWED = {"interactive": {"standard", "global", "priority", "reserved", "provisioned"},
           "minutes": {"standard", "global", "priority", "reserved", "provisioned", "flex"},
           "hours": {"standard", "global", "priority", "reserved", "provisioned", "flex"},
           "deferrable": {"standard", "global", "flex", "batch", "reserved", "provisioned", "priority"},
           "days": {"standard", "global", "flex", "batch", "reserved", "provisioned", "priority"}}
RESIDENCY_BLOCKS = {"us": {"global"}}   # CompanyASaaSProd's US tenants require US-only processing (Chapter 29)


def token_mode_cost(t, model, mode, tokens_in, tokens_out):
    m = MODELS[model]
    ut_in, ut_out = m[mode]
    return tokens_in * t.unit(m["offer"], ut_in, m["name"]) + tokens_out * t.unit(m["offer"], ut_out, m["name"])


def reserved_rate(t, model, months, kind):
    """USD per 1K TPM per hour. The Price List unit reads '1M TPM Hour' but the description and the
    AmazonBedrockService rows for the same SKU say 'per 1K TPM'; the description is used."""
    m = MODELS[model]
    ut = m["reserved"][months][0 if kind == "in" else 1]
    return t.rows(m["offer"], ut, m["name"])[0]["usd_per_unit"]


def reserved_cost(t, model, months, cls, level_in, level_out, shape):
    """Cost of reserving (level_in, level_out) TPM for the whole month, overflow at standard."""
    p_in, p_out = (t.unit(MODELS[model]["offer"], u, MODELS[model]["name"]) for u in MODELS[model]["standard"])
    fee = (level_in / 1000 * reserved_rate(t, model, months, "in")
           + level_out / 1000 * reserved_rate(t, model, months, "out")) * lt.HOURS
    over = 0.0
    for tin, tout in zip(lt.tpm_series(cls, "in", shape), lt.tpm_series(cls, "out", shape)):
        over += max(0.0, tin - level_in) * 60 * p_in + max(0.0, tout - level_out) * 60 * p_out
    return fee + over


def best_reservation(t, model, months, cls, shape, minimum=(100_000, 10_000)):
    """Search reservation levels (on a 5% grid of peak, honouring the tier minimums)."""
    pin, pout = max(lt.tpm_series(cls, "in", shape)), max(lt.tpm_series(cls, "out", shape))
    best = None
    for f in [i / 20 for i in range(1, 21)]:
        li, lo = max(minimum[0], f * pin), max(minimum[1], f * pout)
        c = reserved_cost(t, model, months, cls, li, lo, shape)
        if best is None or c < best[0]:
            best = (c, li, lo)
    return {"cost": best[0], "level_in": best[1], "level_out": best[2]}


def plan(t, shape=None):
    shape = shape or lt.hourly_shape()
    out = []
    for cls, c in lt.CLASSES.items():
        m = MODELS[c["model"]]
        tin, tout = c["requests"] * c["in"], c["requests"] * c["out"]
        opts = {}
        for mode in ("standard", "global", "batch", "flex", "priority"):
            if mode in m:
                opts[mode] = token_mode_cost(t, c["model"], mode, tin, tout)
        if "reserved" in m:
            for months in (1, 3):
                r = best_reservation(t, c["model"], months, cls, shape)
                opts[f"reserved-{months}m"] = r["cost"]
        if "provisioned" in m:
            opts["provisioned-6m (1 MU)"] = t.unit(m["offer"], m["provisioned"]["6m"]) * lt.HOURS
        allowed = ALLOWED[c["latency"]] - RESIDENCY_BLOCKS.get(c["residency"], set())
        feasible = {k: v for k, v in opts.items() if k.split("-")[0].split(" ")[0] in allowed}
        choice = min(feasible, key=feasible.get)
        out.append({"class": cls, "model": c["model"], "latency": c["latency"], "options": opts,
                    "choice": choice, "choice_usd": feasible[choice], "standard_usd": opts["standard"]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t = Tiers(BATCH4)
    rows = plan(t)
    if a.json:
        print(json.dumps(rows, indent=2))
        return rows
    print(f"Price List: {', '.join(f'{o} {t.version(o)}' for o in (FM, BR))}; us-east-1. Volumes [ILLUSTRATIVE].\n")
    for r in rows:
        print(f"{r['class']} ({r['model']}, {r['latency']})")
        for k, v in sorted(r["options"].items(), key=lambda kv: kv[1]):
            mark = "  <- choice" if k == r["choice"] else ""
            print(f"    {k:<24}{v:>12,.0f}{mark}")
    tot_std = sum(r["standard_usd"] for r in rows)
    tot = sum(r["choice_usd"] for r in rows)
    print(f"\nAll classes: standard ${tot_std:,.0f}/month; chosen modes ${tot:,.0f}/month ({1 - tot / tot_std:.0%} lower)")
    return rows


if __name__ == "__main__":
    main()
