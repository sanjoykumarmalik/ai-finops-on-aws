#!/usr/bin/env python3
"""What do we show to whom, how often? Chapter 49.

Formula 49.1 (net value of a report for one audience, per year):
  value = sum over regressions r of  freq_r x excess_r per day x (days unnoticed without it - lag)  - reading cost - tool cost
  lag   = data lag + cadence / 2 + time to act
Regressions here are unit-cost regressions: a prompt that grew, a cache that went cold, a retrieval setting raised.
They are too slow and too small for Chapter 47's anomaly detectors, and they hide inside a total that grows with
volume (masking()). Rates, frequencies and reading times are [ILLUSTRATIVE]; Quick Suite prices [MEASURED].
Status: [TESTED-OFFLINE].
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
from tiered_prices import BATCH7, Tiers  # noqa: E402
from companyasaasprod_platform import DIRECT  # noqa: E402

ENGINEER_H = 100.0                    # loaded cost of an engineer-hour
UNNOTICED_DAYS = 90                   # without showback, the quarterly business review finds it
# regression: (excess USD per day, occurrences a year, owner)
REGRESSIONS = {
    "extraction prompt grows 18% (Chapter 26)": (45.0, 3, "extraction"),
    "tenant cache affinity 0.9 -> 0.7 (Chapters 27, 29)": (5.6, 2, "extraction"),
    "retrieval k raised 8 -> 16 (Chapter 40)": (12.0, 2, "assistant"),
    "agent turn cap raised for one category (Chapter 42)": (20.0, 2, "agent"),
    "new tenant at 2x pages per invoice, not repriced (Chapter 50)": (25.0, 2, "account team"),
}
OWNERS = 6                            # feature owners and their leads who read engineering showback
# option: (data lag days, cadence days, act days, minutes per reading, readings a year, tool USD a year)
OPTIONS = {
    "daily dashboard": (1, 1, 1, 5, 250, None),
    "weekly exception digest": (1, 7, 2, 5, 52, 12.0),
    "monthly review meeting": (5, 30, 5, 60, 12, 0.0),
}


def quick_suite(readers, authors, spice_gb, infra_already_paid=False):
    """Monthly Quick Suite cost: Essentials ($3) for readers, Enterprise ($40) for authors, SPICE, $250 account fee."""
    t = Tiers(BATCH7)
    r = t.unit("AmazonQuickSight", "USE1-Reader-Enterprise-Month")
    a = t.unit("AmazonQuickSight", "USE1-Author-Pro-Enterprise-Month")
    s = t.unit("AmazonQuickSight", "USE1-QS-Enterprise-SPICE")
    infra = 0.0 if infra_already_paid else 250.0      # pricing page, 2026-12-10 (not in the Price List offer)
    return {"readers": readers * r, "authors": authors * a, "SPICE": spice_gb * s, "account fee": infra,
            "total": readers * r + authors * a + spice_gb * s + infra}


def lag(option):
    data, cadence, act = OPTIONS[option][:3]
    return data + cadence / 2 + act


def value(option, owners=OWNERS):
    data, cadence, act, minutes, n, tool = OPTIONS[option]
    if tool is None:                                   # a dashboard needs Quick Suite for every reader
        tool = 12 * quick_suite(owners, 1, 1)["total"]
    caught = sum(f * rate * max(0.0, UNNOTICED_DAYS - lag(option))
                 for rate, f, who in REGRESSIONS.values() if who != "account team")
    reading = minutes / 60 * owners * n * ENGINEER_H
    return {"caught": caught, "reading": reading, "tool": tool, "net": caught - reading - tool}


def masking():
    """A month where total spend is on budget while one feature's cost per outcome rose 40%. [ILLUSTRATIVE]"""
    before = dict(DIRECT)
    volume = {"extraction": 1.12, "assistant": 1.05, "agent": 1.03}
    unit = {"extraction": 0.92, "assistant": 1.40, "agent": 1.15}     # a decision landed; two regressions
    after = {f: before[f] * volume[f] * unit[f] for f in before}
    total = sum(after.values()) / sum(before.values()) - 1
    return {"spend change": total, "budget allows": 0.06, "on budget": total <= 0.06,
            "unit change": {f: unit[f] - 1 for f in unit}}


AUDIENCES = [
    # who, the question they own, what they see, cadence, channel
    ("feature owners", "did my unit cost move, and why?", "CPSO per feature, exceptions only", "weekly", "email digest"),
    ("on call", "is something burning now?", "Chapter 47 alerts", "real time", "pager"),
    ("finance", "does it reconcile, and is the forecast right?", "bill total, tenant statements, forecast error",
     "monthly", "Quick Sight"),
    ("account teams", "is each tenant profitable?", "tenant statement, margin per tenant", "monthly", "Quick Sight"),
    ("platform team", "is the shared pool fair and shrinking?", "pool by component, allocation by driver",
     "monthly", "Quick Sight"),
    ("executives", "is AI getting cheaper per outcome?", "CPSO trend by product, gross margin", "quarterly",
     "one page"),
]


def decide():
    best = max(OPTIONS, key=lambda o: value(o)["net"])
    return {"engineering": best, "dashboard readers": sum(1 for a in AUDIENCES if a[4] == "Quick Sight")}


def main():
    m = masking()
    print(f"Masking [ILLUSTRATIVE]: total spend {m['spend change']:+.1%} vs budget +{m['budget allows']:.0%} "
          f"-> {'green' if m['on budget'] else 'red'}; unit cost per outcome: "
          + ", ".join(f"{f} {c:+.0%}" for f, c in m["unit change"].items()) + "\n")
    print("Formula 49.1, engineering showback options (USD a year):")
    print(f"  {'option':26s} {'lag days':>9s} {'caught':>9s} {'reading':>9s} {'tool':>8s} {'net':>9s}")
    for o in OPTIONS:
        v = value(o)
        print(f"  {o:26s} {lag(o):9.1f} {v['caught']:9,.0f} {v['reading']:9,.0f} {v['tool']:8,.0f} {v['net']:9,.0f}")
    q = quick_suite(19, 2, 1)
    print(f"\nQuick Suite for 19 monthly readers + 2 authors + 1 GB SPICE: ${q['total']:,.2f}/month "
          f"(account fee ${q['account fee']:.0f}); if the fee is already paid: "
          f"${quick_suite(19, 2, 1, True)['total']:,.2f}")
    print(f"\nDecision: engineering gets the {decide()['engineering']}")


if __name__ == "__main__":
    main()
