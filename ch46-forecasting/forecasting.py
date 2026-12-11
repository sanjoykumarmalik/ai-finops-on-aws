#!/usr/bin/env python3
"""Which drivers predict CompanyASaaSProd's AI spend best? A rolling-origin backtest. Chapter 46.

History: 24 simulated months (Dec 2024 to Nov 2026) of AI spend built from volumes x unit costs, with the
book's decisions applied on their dates as step changes in unit cost (Chapters 17, 25, 27, 34, 39 to 42).
Forecasters, each predicting months t+1..t+3 from data up to month t:
  trend       linear trend on the last 6 months of spend (stands in for Cost Explorer's GetCostForecast,
              which models the spend series itself)
  invoices    spend per invoice over the last 3 months x invoice forecast
  drivers_blind      Formula 46.1 without the decision log or the sales pipeline
  drivers_invoices   Formula 46.1 with invoices, not pages, as the extraction driver
  drivers     Formula 46.1: sum over features of volume forecast x current unit cost
              + fixed platform + scheduled changes from the decision log
Volume forecasts use each driver's own 6-month trend (pages, questions, exceptions, invoices), plus known
onboardings from the sales pipeline. Error metric: MAPE and bias over all origins.
Everything here is [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import math
import random

MONTHS = 24
FEATURES = ("extraction", "assistant", "agent")
# Unit cost per driver unit, USD, before any decision; drivers: pages (extraction), questions, exceptions
BASE_UNIT = {"extraction": 0.0105, "assistant": 0.0060, "agent": 0.071}
FIXED = 1_450.0                                                    # shared platform (Chapter 44)
# Decision log: (month index, feature, multiplier on unit cost), month 0 = Dec 2024
DECISIONS = [(9, "extraction", 0.80), (13, "extraction", 0.85), (16, "extraction", 0.93),
             (20, "assistant", 0.66), (22, "assistant", 0.45), (23, "agent", 0.55)]
# Onboardings: (month, invoices per month added, pages per invoice); CompanyC joined at month 8
ONBOARD = [(8, 250_000, 3.4), (18, 60_000, 2.0)]
PIPELINE = [(26, 120_000, 2.2)]                                    # signed, starts Feb 2027


def history(seed=46):
    rng = random.Random(seed)
    out = []
    base_inv = 780_000
    for m in range(MONTHS + 3):
        inv = base_inv * (1.012 ** m)
        pages = inv * 1.95
        for om, add, pp in ONBOARD + PIPELINE:
            if m >= om:
                inv += add
                pages += add * pp
        season = 1 + 0.05 * math.sin(2 * math.pi * (m - 2) / 12)  # quarter-end peaks
        inv, pages = inv * season * rng.gauss(1, 0.02), pages * season * rng.gauss(1, 0.02)
        vol = {"extraction": pages, "assistant": inv * 0.15 * rng.gauss(1, 0.04),
               "agent": inv * 0.045 * rng.gauss(1, 0.04)}
        unit = dict(BASE_UNIT)
        for dm, f, mult in DECISIONS:
            if m >= dm:
                unit[f] *= mult
        spend = FIXED + sum(vol[f] * unit[f] for f in FEATURES)
        out.append({"m": m, "invoices": inv, "vol": vol, "unit": unit, "spend": spend})
    return out


def _trend(ys):
    n = len(ys)
    xm, ym = (n - 1) / 2, sum(ys) / n
    b = sum((i - xm) * (y - ym) for i, y in enumerate(ys)) / sum((i - xm) ** 2 for i in range(n))
    return lambda k: ym + b * (n - 1 - xm + k)


def _onboarded(feat, m):
    """Volume from tenants onboarded (or signed in the pipeline) by month m."""
    per = {"extraction": None, "assistant": 0.15, "agent": 0.045, "invoices": 1.0}[feat]
    return sum((add * pp if per is None else add * per) for om, add, pp in ONBOARD + PIPELINE if m >= om)


def _extraction_part(h, t, k):
    past = h[: t + 1]
    organic = [x["vol"]["extraction"] - _onboarded("extraction", x["m"]) for x in past[-6:]]
    unit = past[-1]["unit"]["extraction"]
    for dm, f, mult in DECISIONS:
        if f == "extraction" and t < dm <= t + k:
            unit *= mult
    return (_trend(organic)(k) + _onboarded("extraction", t + k)) * unit


def forecast(h, t, method, horizon=3):
    """Forecast months t+1..t+horizon using h[0..t]."""
    past = h[: t + 1]
    if method == "trend":
        f = _trend([x["spend"] for x in past[-6:]])
        return [f(k) for k in range(1, horizon + 1)]
    if method == "invoices":
        per = sum(x["spend"] for x in past[-3:]) / sum(x["invoices"] for x in past[-3:])
        f = _trend([x["invoices"] for x in past[-6:]])
        return [per * f(k) for k in range(1, horizon + 1)]
    if method == "drivers_invoices":       # same, but extraction driven by invoices instead of pages
        out = []
        for k in range(1, horizon + 1):
            m = t + k
            per_inv = past[-1]["vol"]["extraction"] * past[-1]["unit"]["extraction"] / past[-1]["invoices"]
            organic = [x["invoices"] - _onboarded("invoices", x["m"]) for x in past[-6:]]
            inv = _trend(organic)(k) + _onboarded("invoices", m)
            for dm, f, mult in DECISIONS:
                if f == "extraction" and t < dm <= m:
                    per_inv *= mult
            rest = forecast(h, t, "drivers", horizon)[k - 1] - _extraction_part(h, t, k)
            out.append(rest + inv * per_inv)
        return out
    if method == "drivers_blind":         # Formula 46.1 without the decision log and the sales pipeline
        out = []
        for k in range(1, horizon + 1):
            total = FIXED
            for feat in FEATURES:
                total += _trend([x["vol"][feat] for x in past[-6:]])(k) * past[-1]["unit"][feat]
            out.append(total)
        return out
    if method == "drivers":
        out = []
        for k in range(1, horizon + 1):
            m = t + k
            total = FIXED
            for feat in FEATURES:
                # fit the trend on organic volume only: known onboardings are steps, not trend
                organic = [x["vol"][feat] - _onboarded(feat, x["m"]) for x in past[-6:]]
                vol = _trend(organic)(k) + _onboarded(feat, m)
                unit = past[-1]["unit"][feat]
                for dm, f, mult in DECISIONS:                       # scheduled decisions not yet in the data
                    if f == feat and t < dm <= m:
                        unit *= mult
                total += vol * unit
            out.append(total)
        return out
    raise ValueError(method)


def backtest(method, start=6, end=MONTHS - 3, horizon=3):
    h = history()
    errs = []
    for t in range(start, end + 1):
        for k, fc in enumerate(forecast(h, t, method, horizon), start=1):
            act = h[t + k]["spend"]
            errs.append((fc - act) / act)
    mape = sum(abs(e) for e in errs) / len(errs)
    return {"mape": mape, "bias": sum(errs) / len(errs), "worst": max(errs, key=abs), "n": len(errs)}


def main():
    h = history()
    print("CompanyASaaSProd AI spend history [ILLUSTRATIVE]: "
          f"Dec 2024 ${h[0]['spend']:,.0f} -> Nov 2026 ${h[MONTHS - 1]['spend']:,.0f}")
    print("\nRolling-origin backtest, horizons 1-3 months, origins Jun 2025 to Aug 2026:")
    for m in ("trend", "invoices", "drivers_blind", "drivers_invoices", "drivers"):
        b = backtest(m)
        print(f"  {m:16s} MAPE {b['mape']:6.1%}   bias {b['bias']:+6.1%}   worst {b['worst']:+6.1%}   ({b['n']} forecasts)")
    t = MONTHS - 1
    print("\nForecast from Nov 2026 (Dec, Jan, Feb):")
    for m in ("trend", "invoices", "drivers"):
        print(f"  {m:9s} " + "  ".join(f"${v:,.0f}" for v in forecast(h, t, m)))
    print("  actual*  " + "  ".join(f"${h[t + k]['spend']:,.0f}" for k in (1, 2, 3)) + "   (*simulated future)")


if __name__ == "__main__":
    main()
