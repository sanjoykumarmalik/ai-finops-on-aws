#!/usr/bin/env python3
"""Monthly cost of each SageMaker AI hosting option for a CompanyASaaSProd model, by traffic shape. Chapter 31.

  real-time     n instances x hourly rate x 730; n = max(2 for availability, instances for peak load)
  serverless    requests x duration x per-second rate(memory) + data in/out x per-GB rate
                (+ provisioned concurrency x seconds x PC rate, when configured)
  asynchronous  one instance x hourly rate x hours up; it can scale to zero, but only stays at zero
                in hours whose requests arrive less often than the scale-in cooldown
  batch transform  job hours x hourly rate; only for work with no per-request latency
  Formula 31.1  serverless beats an always-on fleet below V* = fleet cost / serverless cost per request

Prices: batch5 snapshot (AmazonSageMaker offer 20261209015736, us-east-1, 2026-12-10) [MEASURED].
Latencies and volumes: common/companyasaasprod_ml.py [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
import companyasaasprod_ml as ml  # noqa: E402
import companyasaasprod_traffic as lt  # noqa: E402
from tiered_prices import BATCH5, Tiers  # noqa: E402

SM = "AmazonSageMaker"
HOURS = lt.HOURS
MIN_RT_INSTANCES = 2          # two Availability Zones for a production real-time endpoint
TARGET_UTIL = 0.6             # busy share per instance at peak before adding one


def hourly(t, kind, instance):
    return t.unit(SM, f"USE1-{kind}:{instance}")


def per_second_serverless(t, mem_gb, provisioned=False):
    return t.unit(SM, f"USE1-{'ProvisionedConcurrency:Usage' if provisioned else 'ServerlessInf:Mem'}-{mem_gb}GB")


def data_cost(t, svc):
    gb_in = svc["requests"] * svc["payload_kb_in"] / 1048576
    gb_out = svc["requests"] * svc["payload_kb_out"] / 1048576
    return gb_in * t.unit(SM, "USE1-Hst:Data-Bytes-In") + gb_out * t.unit(SM, "USE1-Hst:Data-Bytes-Out")


def peak_rps(svc, shape=None):
    shape = shape or lt.hourly_shape()
    return svc["requests"] / HOURS / 3600 * max(shape)


def realtime(t, svc, instance):
    lat = svc["latency_ms"][instance] / 1000
    workers = 4 if svc["kind"] == "cpu" else 1           # one request per vCPU on c7i/m7i; one per GPU
    cap = workers / lat * TARGET_UTIL
    n = max(MIN_RT_INSTANCES, math.ceil(peak_rps(svc) / cap))
    return {"instances": n, "usd": n * hourly(t, "Host", instance) * HOURS + data_cost(t, svc)}


def serverless(t, svc, mem_gb, provisioned=0):
    lat = svc["latency_ms"][f"serverless-{mem_gb}GB"] / 1000
    usd = svc["requests"] * lat * per_second_serverless(t, mem_gb, provisioned > 0) + data_cost(t, svc)
    if provisioned:
        usd += provisioned * HOURS * 3600 * t.unit(SM, f"USE1-ProvisionedConcurrency:Mem-{mem_gb}GB")
    return {"usd": usd, "peak_concurrency": peak_rps(svc) * lat}


def asynchronous(t, svc, instance, cooldown_min=15, startup_min=6, shape=None):
    """One instance, scaled to zero when idle. In an hour whose requests arrive more often than the
    scale-in cooldown, the instance never scales in; otherwise each request pays startup + cooldown."""
    shape = shape or lt.hourly_shape()
    per_hour = [svc["requests"] / HOURS * s for s in shape]
    up = sum(1.0 if r * cooldown_min / 60 >= 1 else min(1.0, r * (startup_min + cooldown_min) / 60) for r in per_hour)
    return {"usd": up * hourly(t, "AsyncInf", instance) + data_cost(t, svc), "hours_up": up}


def batch_transform(t, records, instance, latency_ms, workers=4, instances=1, startup_min=6):
    """Job cost: billed instance-hours including startup (illustrative 6 minutes)."""
    hours = records * latency_ms / 1000 / workers / 3600 / instances + startup_min / 60
    return {"usd": hours * instances * hourly(t, "Tsform", instance), "hours": hours}


def breakeven_requests(fleet_usd, per_request_usd):
    """Formula 31.1."""
    return fleet_usd / per_request_usd


def gl_options(t):
    svc = ml.SERVICES["gl-classifier"]
    rows = {"real-time 2 x ml.g6.xlarge (today)": realtime(t, svc, "ml.g6.xlarge")["usd"],
            "real-time 2 x ml.c7i.xlarge": realtime(t, svc, "ml.c7i.xlarge")["usd"],
            "asynchronous 1 x ml.c7i.xlarge": asynchronous(t, svc, "ml.c7i.xlarge")["usd"],
            "serverless 2 GB": serverless(t, svc, 2)["usd"],
            "serverless 2 GB + 1 provisioned concurrency": serverless(t, svc, 2, provisioned=1)["usd"]}
    per_req = (serverless(t, svc, 2)["usd"] - data_cost(t, svc)) / svc["requests"]
    v_star = breakeven_requests(realtime(t, svc, "ml.c7i.xlarge")["usd"] - data_cost(t, svc), per_req)
    return rows, v_star, serverless(t, svc, 2)["peak_concurrency"]


def reranker_options(t):
    svc = ml.SERVICES["reranker"]
    out = {}
    for inst in ("ml.g6.xlarge", "ml.inf2.xlarge", "ml.c7i.xlarge"):
        ok = svc["latency_ms"][inst] <= svc["slo_ms"]
        out[f"real-time 2 x {inst}"] = (realtime(t, svc, inst)["usd"], ok)
    out["serverless 6 GB (CPU only)"] = (serverless(t, svc, 6)["usd"], svc["latency_ms"]["serverless-6GB"] <= svc["slo_ms"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t = Tiers(BATCH5)
    gl, v_star, conc = gl_options(t)
    rr = reranker_options(t)
    if a.json:
        print(json.dumps({"gl": gl, "v_star": v_star, "reranker": rr}, indent=2))
        return gl
    print(f"SageMaker AI hosting, us-east-1, offer {t.version(SM)}. Latencies and volumes [ILLUSTRATIVE].\n")
    print("GL classifier (1.2M requests/month, CPU model, SLO 2 s):")
    for k, v in gl.items():
        print(f"  {k:<46}${v:>9,.2f}/month")
    print(f"  serverless peak concurrency {conc:.2f}; serverless stays cheaper than 2 x ml.c7i.xlarge below "
          f"{v_star / 1e6:,.0f}M requests/month (Formula 31.1)")
    bt = batch_transform(t, 3_600_000, "ml.c7i.xlarge", 12)
    print(f"  batch transform re-score of 13 weeks (3.6M invoices) on 1 x ml.c7i.xlarge: ${bt['usd']:.2f}, {bt['hours']:.1f} h")
    print("\nReranker (180,000 questions/month, SLO 300 ms):")
    for k, (v, ok) in rr.items():
        print(f"  {k:<46}${v:>9,.2f}/month  {'meets SLO' if ok else 'misses SLO'}")
    return gl


if __name__ == "__main__":
    main()
