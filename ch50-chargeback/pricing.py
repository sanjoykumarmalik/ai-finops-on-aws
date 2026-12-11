#!/usr/bin/env python3
"""Per seat, per outcome, or per token, and what margin do we need? Chapter 50.

Cost of goods sold (COGS) per tenant and month, Formula 3.5's terms after the decisions already approved =
    AI cost (Chapter 45's tenant statement, L3 reference)
  + Chapter 25's routing policy D: extraction model USD 21,822 instead of 11,598, split by extraction tokens
  + extraction reviews: policy D review rate 0.49% x 4 minutes x USD 45/hour (USD 3.00 each)
  + escape rework: policy D escape rate 0.17% x USD 30 (Chapter 3's R)
    (reviews and escapes are split by each tenant's relative review rate)
  + exceptions x human and wrong-resolution cost per exception (Chapter 41: USD 215.2k - agent USD 3.8k over 54k)
                x the tenant's exception-cost factor (Chapter 45)
Correction: an earlier draft of this chapter left out escape rework and used the pre-routing
review rate. Prices were raised to keep every tenant above the floor.
Formula 50.1 (price floor):  floor per outcome = COGS per outcome / (1 - target gross margin)
Formula 50.2 (add-on floor): floor per month   = added COGS per month / (1 - target gross margin)
Pricing schemes are calibrated to the same total revenue, so they differ only in who pays it.
Prices, seats, review rates and the target margin are [ILLUSTRATIVE]; AI costs come from Chapters 44 and 45.
Status: [TESTED-OFFLINE].
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ch45-tenant-attribution"))
import tenant_attribution as ta  # noqa: E402  (inserts common, ch44 and ch12)
import companyasaasprod_platform as lp  # noqa: E402

TARGET_MARGIN = 0.70
REVIEW_USD = 4.0 / 60 * 45.0                                 # USD 3.00 per extraction review
HUMAN_PER_EXCEPTION = (215_200 - 3_833) / 54_000             # Chapter 41, after workflow-then-agent
RELATIVE_REVIEW = {"t-companyb": 0.008, "t-companyc": 0.016, "t-companyd": 0.009, "t-longtail": 0.009}   # relative only
POLICY_D = {"model": 21_822.0, "baseline_model": 11_598.0, "review": 0.0049, "escape": 0.0017}   # Chapter 25
REWORK_USD = 30.0                                            # Chapter 3, R
PLAN = {"t-companyb": "enterprise", "t-companyc": "growth", "t-companyd": "starter", "t-longtail": "starter"}
PRICE = {"enterprise": 0.75, "growth": 1.20, "starter": 1.25}  # USD per invoice posted correctly within SLA
SEATS = {"t-companyb": 40, "t-companyc": 25, "t-companyd": 6, "t-longtail": 450}   # AP users at the tenant(s)


def cogs():
    ai = {t: sum(line[t] for line in ta.truth().values()) for t in lp.TENANTS}
    tok = {t: ta.INVOICES[t] * (4_000 + 1_000 * ta.PAGES[t]) * ta.RETRY[t] for t in lp.TENANTS}
    avg = sum(ta.INVOICES[t] * RELATIVE_REVIEW[t] for t in lp.TENANTS) / sum(ta.INVOICES.values())
    delta = POLICY_D["model"] - POLICY_D["baseline_model"]
    out = {}
    for t in lp.TENANTS:
        inv, rel = ta.INVOICES[t], RELATIVE_REVIEW[t] / avg
        model = ai[t] + delta * tok[t] / sum(tok.values())
        reviews = inv * POLICY_D["review"] * rel * REVIEW_USD
        rework = inv * POLICY_D["escape"] * rel * REWORK_USD
        exc = lp.OUTCOMES["agent"] * lp.TENANT_SHARE["agent"][t] * ta.AGENT_FACTOR[t] * HUMAN_PER_EXCEPTION
        total = model + reviews + rework + exc
        out[t] = {"invoices": inv, "AI": model, "reviews": reviews, "rework": rework, "exceptions": exc,
                  "total": total, "per invoice": total / inv, "floor": total / inv / (1 - TARGET_MARGIN)}
    return out


def revenue(scheme):
    c = cogs()
    per_outcome = {t: ta.INVOICES[t] * PRICE[PLAN[t]] for t in lp.TENANTS}
    total = sum(per_outcome.values())
    if scheme == "per outcome":
        return per_outcome
    if scheme == "per seat":
        seat = total / sum(SEATS.values())
        return {t: SEATS[t] * seat for t in lp.TENANTS}
    if scheme == "per token":                                     # AI cost passed through with one markup
        m = total / sum(c[t]["AI"] for t in lp.TENANTS)
        return {t: c[t]["AI"] * m for t in lp.TENANTS}
    raise ValueError(scheme)


def margins(scheme):
    c, r = cogs(), revenue(scheme)
    return {t: 1 - c[t]["total"] / r[t] for t in lp.TENANTS}


def markup_per_token():
    c = cogs()
    return sum(revenue("per outcome").values()) / sum(c[t]["AI"] for t in lp.TENANTS)


def seat_compression(automation_gain=0.25, seat_elasticity=0.8):
    """Per-seat revenue when the agent removes `automation_gain` of the tenants' AP work. [ILLUSTRATIVE]"""
    return -automation_gain * seat_elasticity


def addon_floor(added_cogs_month):
    """Formula 50.2."""
    return added_cogs_month / (1 - TARGET_MARGIN)


ADDONS = {
    # name: (added COGS or saving per month, invoices affected, source)
    "per-tenant GL model (Chapter 32)": (197.0, None, "premium feature"),
    "'next business day' SLA (Chapters 24, 28)": (-2_636.0, 600_000, "too small to offer as a discount"),
    "Regional residency for starter tenants (Chapter 29)": (382.0, 350_000, "included in plan price"),
}


def decide():
    m = {s: margins(s) for s in ("per seat", "per outcome", "per token")}
    ok = [s for s, v in m.items() if min(v.values()) >= TARGET_MARGIN]
    return ok[0] if ok else None


def main():
    c = cogs()
    print("COGS per tenant, November [ILLUSTRATIVE human rates; AI from Chapter 45]")
    print(f"  {'tenant':11s} {'AI':>8s} {'reviews':>8s} {'rework':>8s} {'exceptions':>11s} {'total':>9s} "
          f"{'/invoice':>9s} {'floor':>7s} {'price':>7s}")
    for t, v in c.items():
        print(f"  {t:11s} {v['AI']:8,.0f} {v['reviews']:8,.0f} {v['rework']:8,.0f} {v['exceptions']:11,.0f} "
              f"{v['total']:9,.0f} {v['per invoice']:9.4f} {v['floor']:7.3f} {PRICE[PLAN[t]]:7.2f}")
    tot = sum(v["total"] for v in c.values())
    print(f"  AI is {sum(v['AI'] for v in c.values()) / tot:.1%} of COGS; rework "
          f"{sum(v['rework'] for v in c.values()) / tot:.1%}; exceptions "
          f"{sum(v['exceptions'] for v in c.values()) / tot:.1%}\n")
    print("Gross margin per tenant, schemes calibrated to the same revenue "
          f"(USD {sum(revenue('per outcome').values()):,.0f}/month):")
    print(f"  {'scheme':12s}" + "".join(f"{t:>12s}" for t in lp.TENANTS))
    for s in ("per seat", "per outcome", "per token"):
        print(f"  {s:12s}" + "".join(f"{v:12.1%}" for v in margins(s).values()))
    print(f"  per token needs a markup of {markup_per_token():.0f}x on AI cost to earn the same revenue")
    print(f"  per seat: a 25% automation gain cuts seat revenue by {-seat_compression():.0%}\n")
    print("Add-ons (Formula 50.2):")
    for n, (usd, inv, how) in ADDONS.items():
        if inv:
            print(f"  {n:52s} USD {usd:+,.0f}/month = USD {usd / inv:+.4f} per invoice -> {how}")
        else:
            print(f"  {n:52s} USD {usd:+,.0f}/month -> price floor USD {addon_floor(usd):,.0f}/month ({how})")
    print(f"\nDecision: {decide()}, target gross margin {TARGET_MARGIN:.0%}")


if __name__ == "__main__":
    main()
