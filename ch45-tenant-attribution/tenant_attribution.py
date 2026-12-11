#!/usr/bin/env python3
"""Tenant cost attribution at four levels of evidence, and the monthly tenant cost statement. Chapter 45.

Reference ("true") tenant cost for November is built from activity (Formula 45.1):
  extraction model  tokens per invoice grow with pages: 4,000 + 1,000 x pages, x retry factor per tenant
  OCR               pages (Chapter 14)          GL classifier   invoices
  assistant         questions                   agent           exceptions x tenant cost factor (category mix)
  platform          Chapter 44 activity allocation per feature, then the tenant's share of that feature's activity
Levels of evidence:
  L0  whole AI bill by invoice count
  L1  tags only: CompanyB's application inference profile (Chapter 4) is exact; everything else by invoice count
  L2  each feature's cost by its outcome count (invoices, questions, exceptions)
  L3  request-level ledger (Chapter 12) + pages + agent sessions + platform drivers; the only error left is the
      ledger's unattributed share, which is reported, not spread
Error metric: |attributed - true| / true per tenant. Prices behind the feature totals are [MEASURED] in their
chapters; tenant profiles are [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch44-shared-allocation"), str(ROOT / "ch12-cost-ledger")]
import allocation as al  # noqa: E402
import companyasaasprod_platform as lp  # noqa: E402

INVOICES = {"t-companyb": 600_000, "t-companyc": 250_000, "t-companyd": 50_000, "t-longtail": 300_000}
PAGES = {"t-companyb": 2.1, "t-companyc": 3.4, "t-companyd": 1.6, "t-longtail": 1.8}
RETRY = {"t-companyb": 1.04, "t-companyc": 1.09, "t-companyd": 1.05, "t-longtail": 1.07}      # attempts per invoice
AGENT_FACTOR = {"t-companyb": 0.9, "t-companyc": 1.0, "t-companyd": 1.1, "t-longtail": 1.25}   # cost per exception, relative
FEATURE_COST = {"extraction_model": 12_400.0, "ocr": 2_538.0, "gl": 156.0,
                "assistant": lp.DIRECT["assistant"], "agent": lp.DIRECT["agent"]}
UNATTRIBUTED_SHARE = 0.002          # Chapter 12, threshold 0.99
LEDGER_OPERATING_USD = 25.0 + 31.15  # Athena ledger builds + invocation-log ingestion (Chapter 44 pool lines)


def _split(total, weights):
    s = sum(weights.values())
    return {t: total * w / s for t, w in weights.items()}


def truth():
    """Reference cost per tenant and line."""
    tok = {t: INVOICES[t] * (4_000 + 1_000 * PAGES[t]) * RETRY[t] for t in lp.TENANTS}
    pages = {t: INVOICES[t] * PAGES[t] for t in lp.TENANTS}
    exc = {t: lp.TENANT_SHARE["agent"][t] * AGENT_FACTOR[t] for t in lp.TENANTS}
    lines = {
        "extraction model": _split(FEATURE_COST["extraction_model"], tok),
        "OCR": _split(FEATURE_COST["ocr"], pages),
        "GL classifier": _split(FEATURE_COST["gl"], INVOICES),
        "assistant": _split(FEATURE_COST["assistant"], lp.TENANT_SHARE["assistant"]),
        "agent": _split(FEATURE_COST["agent"], exc),
    }
    act = al.allocate("activity")
    plat = {t: 0.0 for t in lp.TENANTS}
    for f in lp.FEATURES:
        w = pages if f == "extraction" else lp.TENANT_SHARE[f]        # gateway bytes and GPU time follow pages
        for t, v in _split(act[f], w).items():
            plat[t] += v
    lines["platform share"] = plat
    return lines


def totals(lines):
    return {t: sum(l[t] for l in lines.values()) for t in lp.TENANTS}


def level(n):
    tr = truth()
    tot = totals(tr)
    if n == 3:
        return {t: v * (1 - UNATTRIBUTED_SHARE) for t, v in tot.items()}
    if n == 0:
        return _split(sum(tot.values()), INVOICES)
    if n == 1:      # CompanyB's application inference profile tags its extraction model cost exactly (Chapter 4)
        model = tr["extraction model"]
        others = {t: INVOICES[t] for t in lp.TENANTS if t != "t-companyb"}
        out = {"t-companyb": model["t-companyb"], **_split(sum(model.values()) - model["t-companyb"], others)}
        rest = sum(tot.values()) - sum(model.values())
        return {t: out[t] + v for t, v in _split(rest, INVOICES).items()}
    act = al.allocate("activity")
    ext = sum(tr[k][t] for k in ("extraction model", "OCR", "GL classifier") for t in lp.TENANTS)
    feat = {"extraction": ext + act["extraction"], "assistant": FEATURE_COST["assistant"] + act["assistant"],
            "agent": FEATURE_COST["agent"] + act["agent"]}
    out = {t: 0.0 for t in lp.TENANTS}
    for f, cost in feat.items():
        for t, v in _split(cost, INVOICES if f == "extraction" else lp.TENANT_SHARE[f]).items():
            out[t] += v
    return out


def errors():
    tr = totals(truth())
    return {n: {t: (level(n)[t] - tr[t]) / tr[t] for t in lp.TENANTS} for n in range(4)}


def statement(tenant, lines=None):
    lines = lines or truth()
    rows = [(k, v[tenant]) for k, v in lines.items()]
    total = sum(v for _, v in rows)
    return rows, total


def main():
    tr = truth()
    tot = totals(tr)
    print("Tenant cost, November 2026, reference attribution (Formula 45.1) [ILLUSTRATIVE profiles]\n")
    print(f"  {'line':18s}" + "".join(f"{t:>12s}" for t in lp.TENANTS))
    for k, v in tr.items():
        print(f"  {k:18s}" + "".join(f"{v[t]:12,.0f}" for t in lp.TENANTS))
    print(f"  {'total':18s}" + "".join(f"{tot[t]:12,.0f}" for t in lp.TENANTS))
    print(f"  {'per invoice':18s}" + "".join(f"{tot[t] / INVOICES[t]:12.5f}" for t in lp.TENANTS))
    print("\nAttribution error by level of evidence (attributed vs reference):")
    names = {0: "L0 AI bill by invoices", 1: "L1 tags + invoices", 2: "L2 features by outcomes",
             3: "L3 request ledger + drivers"}
    for n, e in errors().items():
        print(f"  {names[n]:30s}" + "".join(f"{e[t]:+12.1%}" for t in lp.TENANTS)
              + f"   worst {max(abs(x) for x in e.values()):5.1%}")
    print(f"\nL3 operating cost ${LEDGER_OPERATING_USD:.2f}/month; unattributed {UNATTRIBUTED_SHARE:.1%} "
          f"= ${sum(tot.values()) * UNATTRIBUTED_SHARE:,.2f} reported as its own line")
    return tr


if __name__ == "__main__":
    main()
