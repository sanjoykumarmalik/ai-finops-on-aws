#!/usr/bin/env python3
"""Which limits stop spend automatically, and which only alert? Chapter 48.

Formula 48.1 (value of an automatic stop at level k, per year):
  V(k) = sum over anomalies a, response cases c:
           freq_a x p_c x [ rate_a x (t_human_c - t_stop) - outage_h x unblock_h ]   when t_stop < t_human_c
       - false_stops(k) x outage_h x unblock_h
  t_stop    = headroom(k) / rate_a + notification delay   (the stop fires only once the excess uses up the headroom)
  t_human_c = when a person would have stopped it without the automatic stop (token alarm + response, Chapter 47),
              capped by the anomaly's natural duration
  A stop is worth automating when V(k) > 0 for some level k. Every stop, true or false, stops the legitimate
  work in its scope until someone lifts it: that is the outage_h x unblock_h term.

The scope of the stop decides outage_h: an account-level Bedrock block stops every feature of every tenant;
a per-tenant gateway quota defers one tenant's excess to the batch queue; a per-task budget stops one task.
Rates, frequencies, response times and outage costs are [ILLUSTRATIVE]; CompanyASaaSProd's Bedrock token spend
(USD 13,700 a month after Chapters 38 to 43) comes from Chapters 38 to 43. Status: [TESTED-OFFLINE].
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
sys.path.insert(0, str(ROOT / "ch47-anomaly-detection"))
import anomaly_economics as ae  # noqa: E402
from companyasaasprod_platform import OUTCOMES  # noqa: E402

DAILY = ae.DAILY_BEDROCK                    # USD 457 of Bedrock token spend on a normal day
NOTIFY_H = 1 / 6                            # spend reflected in about 5 minutes, action in about 10
# when a person stops an anomaly without help: (probability, hours after it starts)
CASES = {"staffed hours": (0.45, 0.25 + 0.5), "night, paged": (0.45, 0.25 + 3.0), "page missed": (0.10, 12.0)}
UNBLOCK_H = 1.5                             # find the cause, then raise the budget amount from the management account

# Outage cost of one hour with Bedrock blocked in the production account [ILLUSTRATIVE unit costs]
COMPANYB_INVOICES_H = 600_000 / 730            # CompanyB's 30-minute SLA is the only one an hour's delay breaches
SLA_CREDIT = 0.50                           # USD per CompanyB invoice posted late, from its contract
SUPPORT_TICKET = 4.0                        # an unanswered assistant question becomes a support ticket
HUMAN_EXCEPTION = 12.0                      # an exception the agent cannot take goes to an AP specialist


def outage_per_hour():
    parts = {"CompanyB SLA credits": COMPANYB_INVOICES_H * SLA_CREDIT,
             "assistant questions to support": OUTCOMES["assistant"] / 730 * SUPPORT_TICKET,
             "agent exceptions to people": OUTCOMES["agent"] / 730 * HUMAN_EXCEPTION}
    return parts, sum(parts.values())


# Bedrock-visible anomalies from Chapter 47: (excess USD/h, natural duration h, occurrences a year)
BEDROCK_ANOMALIES = {n: ae.ANOMALIES[n][:3] for n in ae.ANOMALIES if "token alarm" in ae.ANOMALIES[n][3]}
# how often a legitimate day reaches k x a normal day (Query 48.1 measures this on your CUR) [ILLUSTRATIVE]
FALSE_STOPS = {1.5: 14.0, 2.0: 4.0, 3.0: 0.5, 5.0: 0.05, 10.0: 0.0}


def stop_value(k, outage_h=None, unblock_h=UNBLOCK_H, anomalies=None, false_stops=None, cases=CASES):
    """Formula 48.1 for a daily AI cost budget with blocking at k x a normal day. Returns (value, detail)."""
    outage_h = outage_per_hour()[1] if outage_h is None else outage_h
    anomalies = BEDROCK_ANOMALIES if anomalies is None else anomalies
    false_stops = FALSE_STOPS if false_stops is None else false_stops
    stop_cost = outage_h * unblock_h
    detail, total = {}, 0.0
    for name, (rate, dur, freq) in anomalies.items():
        t_stop = (k - 1) * DAILY / rate + NOTIFY_H
        v = 0.0
        for p, t_human in cases.values():
            t_h = min(t_human, dur)
            if t_stop < t_h:
                v += p * (rate * (t_h - t_stop) - stop_cost)
        detail[name] = freq * v
        total += freq * v
    detail["false stops"] = -false_stops[k] * stop_cost
    return total + detail["false stops"], detail


# Sandbox accounts: a monthly AI cost budget per account, blocking at 100% [ILLUSTRATIVE]
SANDBOX = {"accounts": 6, "budget": 500.0, "engineer_h": 90.0, "unblock_h": 4.0,
           "runaway": (30.0, 60.0, 2.0),          # an experiment left looping over a weekend, per account a year
           "false_stops": 3.0,                     # an experiment legitimately needs more, per account a year
           "human_h": 60.0}                        # nobody watches a sandbox over a weekend


def sandbox_value():
    s = SANDBOX
    rate, dur, freq = s["runaway"]
    t_stop = 0.5 * s["budget"] / rate + NOTIFY_H              # on average half the month's budget is left
    stop_cost = s["engineer_h"] * s["unblock_h"]
    per_account = freq * (rate * (min(s["human_h"], dur) - t_stop) - stop_cost) - s["false_stops"] * stop_cost
    return s["accounts"] * per_account


# Per-tenant token quota at CompanyASaaSProd's gateway: excess goes to the batch queue (Chapter 28) instead of failing.
# Deferring a Standard-plan tenant costs nothing inside its 4-business-hour SLA; deferring CompanyB breaches 30 min.
TENANT_QUOTA = 1.5                                         # x the tenant's contracted daily tokens
QUOTA_LIFT_H = 4.0                                         # account team confirms with the tenant and lifts it


def tenant_quota_value(sla_minutes):
    rate, dur, freq = ae.ANOMALIES["one tenant's volume doubles"][:3]
    t_stop = (TENANT_QUOTA - 1) * 24.0                     # a doubling reaches 1.5x a day's tokens after 12 hours
    t_human = ae.LATENCY_H["ledger (daily)"] + ae.RESPONSE_H
    saved = rate * (min(t_human, dur) - t_stop)
    # once the quota is reached, ALL of the tenant's new work is deferred, legitimate invoices included, until the
    # account team lifts it (4 hours). That costs SLA credits only when the SLA is shorter than the batch queue's hour.
    breach_h = COMPANYB_INVOICES_H * SLA_CREDIT if sla_minutes < 60 else 0.0
    return freq * (saved - breach_h * QUOTA_LIFT_H)


# What each limit does when it is reached [MEASURED behaviour from the documentation, 2026-12-10]
CONTROLS = [
    ("Bedrock service quotas (tokens and requests per minute)", "account x model", "stops (throttles)",
     "immediate", "ceiling on the worst rate; size it to peak (Chapter 26), not to the default"),
    ("Per-task budget and turn cap (Chapter 42)", "one agent task", "stops", "immediate",
     "escalates the exception to a person"),
    ("Per-tenant token quota in the gateway", "one tenant", "defers to batch", "immediate",
     "Standard plan only; CompanyB alerts"),
    ("AI cost budget, account level, blocking on", "linked accounts", "stops all Bedrock inference",
     "minutes", "only at 100% of the amount; lifts next period or when the amount is raised"),
    ("Budget action APPLY_IAM_POLICY / APPLY_SCP_POLICY", "role or account", "stops what the policy denies",
     "hours (Budgets data)", "AUTOMATIC or MANUAL approval"),
    ("AI cost budget for users, groups or IAM principals (preview)", "each principal", "alerts only",
     "minutes", "notifications; no blocking"),
    ("AWS Budgets cost budget", "any filter", "alerts only", "hours", "free unless action-enabled"),
    ("Cost Anomaly Detection", "service, account, tag", "alerts only", "up to 24 hours", "Chapter 47"),
    ("SCP denying commitment purchases", "organization", "prevents", "immediate",
     "Savings Plans, Capacity Blocks, Provisioned Throughput only through an approved role"),
]


def decide():
    v = {k: stop_value(k)[0] for k in FALSE_STOPS}
    best = max(v, key=v.get)
    return {"production account block": f"block at {best:g}x a normal day" if v[best] > 0 else "alert only",
            "sandbox account block": "block at 100% of the monthly budget" if sandbox_value() > 0 else "alert only",
            "Standard-plan tenant quota": "defer" if tenant_quota_value(240) > 0 else "alert only",
            "CompanyB tenant quota": "defer" if tenant_quota_value(30) > 0 else "alert only"}


def main():
    parts, out = outage_per_hour()
    print("Cost of one hour with Bedrock blocked in production [ILLUSTRATIVE unit costs]")
    for n, c in parts.items():
        print(f"  {n:34s} ${c:8,.0f}")
    print(f"  {'total':34s} ${out:8,.0f}   x {UNBLOCK_H} h to lift = ${out * UNBLOCK_H:,.0f} per stop\n")
    print("Formula 48.1: annual value of blocking production at k x a normal day (USD 457)")
    names = list(BEDROCK_ANOMALIES) + ["false stops"]
    short = {n: n.split(":")[0].split(" (")[0].replace(" to a 10x model", "").replace("extraction ", "") for n in names}
    print(f"  {'k':>5s}" + "".join(f"{short[n]:>20s}" for n in names) + f"{'total':>10s}")
    for k in FALSE_STOPS:
        tot, d = stop_value(k)
        print(f"  {k:5g}" + "".join(f"{d[n] + 0:20,.0f}" for n in names) + f"{tot:10,.0f}")
    print(f"\nSandbox accounts, block at 100% of USD {SANDBOX['budget']:.0f}/month: "
          f"${sandbox_value():,.0f} a year for {SANDBOX['accounts']} accounts")
    print(f"Tenant quota at {TENANT_QUOTA}x: Standard plan ${tenant_quota_value(240):,.0f} a year, "
          f"CompanyB ${tenant_quota_value(30):,.0f}\n")
    for n, d in decide().items():
        print(f"  {n:28s} -> {d}")


if __name__ == "__main__":
    main()
