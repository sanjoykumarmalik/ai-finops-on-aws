#!/usr/bin/env python3
"""What must be caught within an hour, and what can wait a day? Chapter 47.

Formula 47.1 (loss from one anomaly before someone acts):
  loss = excess spend per hour x (detection latency + response time), capped by the anomaly's natural end
Formula 47.2 (annual expected loss of a detection method for one anomaly type):
  E[loss] = occurrences per year x loss(method latency)
A method is worth adding when the expected loss it removes exceeds its cost.

Detection methods and latencies on 2026-12-10:
  token alarm       CloudWatch anomaly-detection alarm on AWS/Bedrock token metrics per model (1-minute
                    metrics, 3 evaluation periods of 5 minutes): about 15 minutes   [ILLUSTRATIVE latency]
  AI cost budget    a DAILY Budgets AI cost budget on Bedrock token spend at 150% of a normal day: spend is
                    reflected in about 5 minutes and notified in 7 to 9 (Classmethod, Dec 2026), but only once
                    the excess has used up the headroom: latency = headroom / excess rate + 10 minutes
  ledger (daily)    per-tenant daily check on the Chapter 12 ledger after CUR delivery: about 30 hours
  Cost Anomaly Det. runs about three times a day on Cost Explorer data that lags up to 24 hours: 24 hours
Excess spend rates and frequencies are [ILLUSTRATIVE]; alarm prices [MEASURED].
Status: [TESTED-OFFLINE].
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
from tiered_prices import BATCH7, Tiers  # noqa: E402

RESPONSE_H = 0.5                     # on-call acknowledges and acts (or an automatic action fires)
LATENCY_H = {"token alarm": 0.25, "AI cost budget": 1 / 6, "ledger (daily)": 30.0, "Cost Anomaly Detection": 24.0}
# name: (excess USD per hour, natural duration in hours if nobody acts, occurrences per year, which methods see it)
ANOMALIES = {
    "leaked key: top model at quota": (2_400.0, 168.0, 0.2, {"token alarm", "AI cost budget", "Cost Anomaly Detection"}),
    "extraction retry storm": (55.0, 72.0, 2.0, {"token alarm", "AI cost budget", "Cost Anomaly Detection", "ledger (daily)"}),
    "agent loop storm (capped $0.85/task)": (20.0, 48.0, 2.0, {"token alarm", "AI cost budget", "ledger (daily)"}),
    "routing slip to a 10x model": (150.0, 336.0, 1.0, {"token alarm", "AI cost budget", "Cost Anomaly Detection"}),
    "idle GPU endpoint left running": (1.2, 720.0, 3.0, {"Cost Anomaly Detection", "ledger (daily)"}),
    "one tenant's volume doubles": (8.0, 720.0, 4.0, {"ledger (daily)"}),
}
MODELS_WATCHED = 6                   # token alarms: input and output per model in use
DAILY_BEDROCK = 13_700 / 30          # normal Bedrock token spend per day after Chapters 38 to 43
HEADROOM = 0.5 * DAILY_BEDROCK       # budget at 150% of a normal day


def latency(method, rate):
    if method == "AI cost budget":
        return HEADROOM / rate + 1 / 6
    return LATENCY_H[method]


def alarm_cost():
    t = Tiers(BATCH7)
    per = t.unit("AmazonCloudWatch", "CW:AlarmMonitorUsage")
    # an anomaly-detection alarm is billed as three standard-resolution alarm metrics
    return {"token alarm": MODELS_WATCHED * 2 * 3 * per, "AI cost budget": 0.0, "ledger (daily)": 2.0,
            "Cost Anomaly Detection": 0.0}


def loss(rate, duration, latency):
    return rate * min(duration, latency + RESPONSE_H)


def table():
    out = {}
    for name, (rate, dur, freq, seen) in ANOMALIES.items():
        per = {}
        for m, lat in LATENCY_H.items():
            per[m] = loss(rate, dur, latency(m, rate)) if m in seen else rate * dur   # unseen: natural course
        best = min(per, key=per.get)
        out[name] = {"rate": rate, "freq": freq, "per_event": per, "best": best,
                     "day_loss": loss(rate, dur, 24.0), "hour_loss": loss(rate, dur, 0.25)}
    return out


def decide(threshold=500.0):
    """Anomalies whose loss over a day's latency exceeds the threshold must be caught within an hour."""
    t = table()
    return {n: ("within 1 hour" if r["day_loss"] > threshold else "next day") for n, r in t.items()}


def annual(methods):
    """Expected annual loss when only `methods` are deployed (fastest method that sees each anomaly)."""
    total = 0.0
    for name, (rate, dur, freq, seen) in ANOMALIES.items():
        usable = [latency(m, rate) for m in methods if m in seen]
        total += freq * (loss(rate, dur, min(usable)) if usable else rate * dur)
    return total


def main():
    t = table()
    print("Loss per event by detection method, USD (Formula 47.1) [ILLUSTRATIVE rates]\n")
    print(f"  {'anomaly':38s} {'$/h':>6s}" + "".join(f"{m:>24s}" for m in LATENCY_H))
    for n, r in t.items():
        print(f"  {n:38s} {r['rate']:6,.0f}" + "".join(f"{r['per_event'][m]:24,.0f}" for m in LATENCY_H))
    print()
    for n, d in decide().items():
        print(f"  {n:38s} -> {d}")
    c = alarm_cost()
    print(f"\nMethod cost per month: token alarms ${c['token alarm']:.2f} ({MODELS_WATCHED} models x 2 metrics), "
          f"AI cost budgets $0, Cost Anomaly Detection $0, daily ledger check ~${c['ledger (daily)']:.0f}")
    combos = [("Cost Anomaly Detection",), ("Cost Anomaly Detection", "ledger (daily)"),
              ("AI cost budget", "Cost Anomaly Detection", "ledger (daily)"),
              ("token alarm", "Cost Anomaly Detection", "ledger (daily)"),
              ("token alarm", "AI cost budget", "Cost Anomaly Detection", "ledger (daily)")]
    print("\nExpected annual loss (Formula 47.2):")
    for cmb in combos:
        print(f"  {' + '.join(cmb):70s} ${annual(cmb):9,.0f}")


if __name__ == "__main__":
    main()
