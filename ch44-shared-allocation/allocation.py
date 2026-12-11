#!/usr/bin/env python3
"""Allocating CompanyASaaSProd's shared platform pool to features: four methods compared. Chapter 44.

Pool components are priced from the batch7 snapshot [MEASURED prices; ILLUSTRATIVE counts and volumes].
Methods:
  proportional   pool x feature direct spend / total direct spend         (Chapter 13's default)
  equal          pool / number of features
  two-part       20% of the pool split equally (readiness), 80% by gateway requests
  activity       each component by its own driver (Formula 44.1):
                   alloc(f) = sum over components c of cost(c) x driver_c(f) / sum_g driver_c(g)
Scoring: deviation from the activity method (the causal reference), number of drivers to explain, monthly
compute cost of the method. Formula 44.2 compares NAT and interface endpoints for traffic to Bedrock.
Status: [TESTED-OFFLINE].
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
import companyasaasprod_platform as lp  # noqa: E402
from tiered_prices import BATCH7, Tiers  # noqa: E402

H = 730
COMPONENT_DRIVER = {
    "gateway compute (Fargate)": "gateway_requests",
    "load balancer": "gateway_requests",
    "interface endpoints": "gateway_gb",
    "NAT gateways": "erp_gb",
    "logs (ingest + storage)": "log_gb",
    "metrics and alarms": "metrics",
    "GPU idle capacity": "gpu_requested_hours",
    "evaluation": "evaluation_usd",
    "cost ledger": "gateway_requests",
}


def prices():
    t = Tiers(BATCH7)
    return {
        "fg_vcpu": t.unit("AmazonECS", "USE1-Fargate-ARM-vCPU-Hours:perCPU"),
        "fg_gb": t.unit("AmazonECS", "USE1-Fargate-ARM-GB-Hours"),
        "alb_h": t.unit("AWSELB", "LoadBalancerUsage"), "lcu_h": t.unit("AWSELB", "LCUUsage"),
        "vpce_h": t.unit("AmazonVPC", "USE1-VpcEndpoint-Hours"), "vpce_gb": t.unit("AmazonVPC", "USE1-VpcEndpoint-Bytes"),
        "nat_h": t.unit("AmazonEC2", "NatGateway-Hours"), "nat_gb": t.unit("AmazonEC2", "NatGateway-Bytes"),
        "logs_gb": t.unit("AmazonCloudWatch", "USE1-DataProcessing-Bytes"),
        "logs_store": t.unit("AmazonCloudWatch", "USE1-TimedStorage-ByteHrs"),
        "metric": t.unit("AmazonCloudWatch", "CW:MetricMonitorUsage"),
        "alarm": t.unit("AmazonCloudWatch", "CW:AlarmMonitorUsage"),
    }


def pool(p=None):
    p = p or prices()
    r, d = lp.RESOURCES, lp.DRIVERS
    g = r["gateway_tasks"]
    n_vpce = len(r["endpoints"]["services"]) * r["endpoints"]["azs"]
    log_gb = sum(d["log_gb"].values())
    return {
        "gateway compute (Fargate)": g["count"] * H * (g["vcpu"] * p["fg_vcpu"] + g["gb"] * p["fg_gb"]),
        "load balancer": H * (p["alb_h"] + r["alb"]["avg_lcu"] * p["lcu_h"]),
        "interface endpoints": n_vpce * H * p["vpce_h"] + sum(d["gateway_gb"].values()) * p["vpce_gb"],
        "NAT gateways": r["nat"]["count"] * H * p["nat_h"] + sum(d["erp_gb"].values()) * p["nat_gb"],
        "logs (ingest + storage)": log_gb * p["logs_gb"] + log_gb * r["log_retention_months"] * p["logs_store"],
        "metrics and alarms": sum(d["metrics"].values()) * p["metric"] + r["alarms"] * p["alarm"],
        "GPU idle capacity": r["gpu_idle_usd"],
        "evaluation": sum(d["evaluation_usd"].values()),
        "cost ledger": r["ledger_usd"],
    }


def share(driver):
    tot = sum(driver.values())
    return {f: (driver.get(f, 0.0) / tot if tot else 0.0) for f in lp.FEATURES}


def allocate(method, comp=None):
    comp = comp or pool()
    total = sum(comp.values())
    if method == "proportional":
        s = share(lp.DIRECT)
        return {f: total * s[f] for f in lp.FEATURES}
    if method == "equal":
        return {f: total / len(lp.FEATURES) for f in lp.FEATURES}
    if method == "two-part":
        s = share(lp.DRIVERS["gateway_requests"])
        return {f: 0.2 * total / len(lp.FEATURES) + 0.8 * total * s[f] for f in lp.FEATURES}
    if method == "activity":
        out = {f: 0.0 for f in lp.FEATURES}
        for c, cost in comp.items():
            for f, s in share(lp.DRIVERS[COMPONENT_DRIVER[c]]).items():
                out[f] += cost * s
        return out
    raise ValueError(method)


EXPLAIN = {"proportional": 1, "equal": 0, "two-part": 1, "activity": len(set(COMPONENT_DRIVER.values()))}
COMPUTE_USD = {"proportional": 0.0, "equal": 0.0, "two-part": 0.5, "activity": 2.0}   # Athena scans of driver logs


def compare():
    ref = allocate("activity")
    rows = {}
    for m in ("proportional", "equal", "two-part", "activity"):
        a = allocate(m)
        worst = max(abs(a[f] - ref[f]) / ref[f] for f in lp.FEATURES)
        rows[m] = {"alloc": a, "worst_dev": worst, "drivers": EXPLAIN[m], "compute_usd": COMPUTE_USD[m]}
    return rows


def nat_vs_endpoint(gb, p=None, azs=3):
    """Formula 44.2: monthly cost of sending `gb` to one AWS service via NAT (already running) or an endpoint."""
    p = p or prices()
    nat = gb * p["nat_gb"]
    vpce = azs * H * p["vpce_h"] + gb * p["vpce_gb"]
    breakeven = azs * H * p["vpce_h"] / (p["nat_gb"] - p["vpce_gb"])
    return {"nat": nat, "endpoint": vpce, "breakeven_gb": breakeven}


def main():
    comp = pool()
    total = sum(comp.values())
    print("CompanyASaaSProd shared platform pool, November 2026 (prices us-east-1 2026-12-10 [MEASURED]; counts [ILLUSTRATIVE])")
    for c, v in sorted(comp.items(), key=lambda kv: -kv[1]):
        print(f"  {c:28s} ${v:8,.2f}   driver: {COMPONENT_DRIVER[c]}")
    print(f"  {'total':28s} ${total:8,.2f}\n")
    rows = compare()
    print(f"  {'method':13s} " + " ".join(f"{f:>11s}" for f in lp.FEATURES) + "  worst dev  drivers  $/month to compute")
    for m, r in rows.items():
        print(f"  {m:13s} " + " ".join(f"{r['alloc'][f]:11,.0f}" for f in lp.FEATURES)
              + f"  {r['worst_dev']:8.0%}  {r['drivers']:7d}  {r['compute_usd']:6.2f}")
    act = rows["activity"]["alloc"]
    print("\nPlatform share per outcome (activity method):")
    for f in lp.FEATURES:
        print(f"  {f:11s} ${act[f] / lp.OUTCOMES[f]:.5f} per {'invoice' if f == 'extraction' else 'outcome'}")
    print(f"  Chapter 3 placeholder: $0.00400 per invoice")
    bed = sum(lp.DRIVERS["gateway_gb"].values())
    n = nat_vs_endpoint(bed)
    print(f"\nFormula 44.2, Bedrock traffic {bed:.1f} GB/month: NAT ${n['nat']:.2f} vs endpoint ${n['endpoint']:.2f}; "
          f"endpoint pays above {n['breakeven_gb']:,.0f} GB/month per service")
    return rows


if __name__ == "__main__":
    main()
