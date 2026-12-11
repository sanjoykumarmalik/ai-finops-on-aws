#!/usr/bin/env python3
"""Right-size CompanyASaaSProd's GPU node by CPSO at the latency SLO. Chapter 34.

Chapter 33 found doc-layout and the reranker idle and eval-batch inefficient on one g6.12xlarge. This
script tests candidate layouts for the two serving pods against four constraints at the weekday peak:

  1. accelerator capacity at the SLO used <= 70% (Chapter 33's band), with per-instance speed factors
  2. host vCPU at peak <= 70%, and host memory fits (pages are rendered on the CPU)
  3. the accelerator runs both models (doc-layout is not compiled for AWS Neuron)
  4. at least 2 instances per serving pod (one Availability Zone failure must not stop the SLO)

and moves eval-batch to its own g6.xlarge that runs only during the job (the promise from Chapter 13).
Prices and instance shapes: batch5 snapshot, EC2 BoxUsage rows [MEASURED]; Lab 34.1 checks shapes with
DescribeInstanceTypes. Speed factors, CPU and memory needs: [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch33-gpu-utilization")]
import gpu_util as gu  # noqa: E402
import companyasaasprod_traffic as lt  # noqa: E402
from tiered_prices import BATCH5, Tiers  # noqa: E402

# vCPU, GiB, accelerators, accelerator kind. [MEASURED: Price List attributes in the batch5 snapshot;
# Lab 34.1 checks them with DescribeInstanceTypes]
SHAPES = {"g6.xlarge": (4, 16, 1, "L4"), "g6.2xlarge": (8, 32, 1, "L4"), "g6.12xlarge": (48, 192, 4, "L4"),
          "g6e.xlarge": (4, 32, 1, "L40S"), "g5.xlarge": (4, 16, 1, "A10G"), "inf2.xlarge": (4, 16, 1, "Inferentia2")}
# Throughput relative to one L4 for the same model and precision [ILLUSTRATIVE; from the load test]
SPEED = {"L4": 1.0, "A10G": 1.1, "L40S": 2.0, "Inferentia2": 1.2}
# Host needs per service: vCPU-seconds per unit, resident GiB, accelerators that can run it
HOST = {"doc-layout": {"vcpu_s": 0.5, "gib": 12, "runs_on": {"L4", "A10G", "L40S"}},
        "reranker": {"vcpu_s": 0.6, "gib": 8, "runs_on": {"L4", "A10G", "L40S", "Inferentia2"}}}
SYSTEM_GIB, BAND = 3, 0.70
EVAL_HOURS_TODAY, EVAL_HOURS_BF16 = 6.0, None   # bf16 hours computed from Chapter 33's best config


def peak_rate(name):
    p = gu.PODS[name]
    return p["monthly"] / (lt.HOURS * 3600) * gu.PEAK_FACTOR


def check(layout, t):
    """layout: list of (instance, count, [services]). Returns cost and the first failed constraint, if any."""
    usd, failures, detail = 0.0, [], {}
    for inst, count, services in layout:
        vcpu, gib, acc, kind = SHAPES[inst]
        usd += count * t.unit("AmazonEC2", f"BoxUsage:{inst}") * lt.HOURS
        if count < 2:
            failures.append(f"{inst}: fewer than 2 instances")
        gpu_share = cpu = mem = 0.0
        for s in services:
            if kind not in HOST[s]["runs_on"]:
                failures.append(f"{s} does not run on {kind}")
                continue
            # with one instance lost, the survivors carry the peak
            per_inst = peak_rate(s) / max(1, count - 1)
            gpu_share += per_inst / (gu.capacity_per_gpu(gu.PODS[s], gu.PODS[s]["best"]) * SPEED[kind] * acc)
            cpu += per_inst * HOST[s]["vcpu_s"] / vcpu
            mem += HOST[s]["gib"]
        mem += SYSTEM_GIB
        detail[inst] = {"accelerator_at_peak": gpu_share, "vcpu_at_peak": cpu, "gib": mem}
        if gpu_share > BAND:
            failures.append(f"{inst}: accelerator {gpu_share:.0%} at peak")
        if cpu > BAND:
            failures.append(f"{inst}: vCPU {cpu:.0%} at peak")
        if mem > gib:
            failures.append(f"{inst}: needs {mem:.0f} GiB of {gib}")
    return {"usd": usd, "failures": failures, "detail": detail}


def eval_batch(t, bf16=True):
    p = gu.PODS["eval-batch"]
    cfg = p["best"] if bf16 else p["today"]
    per_s = cfg["batch"] / (gu.batch_ms(cfg, cfg["batch"]) / 1000)
    hours_per_day = p["monthly"] / 30.4 / per_s / 3600
    return {"hours_per_day": hours_per_day,
            "usd": hours_per_day * 30.4 * t.unit("AmazonEC2", "BoxUsage:g6.xlarge")}


LAYOUTS = {
    "today: 1 x g6.12xlarge (all pods)": [("g6.12xlarge", 1, ["doc-layout", "reranker"])],
    "A 2 x g6.xlarge shared": [("g6.xlarge", 2, ["doc-layout", "reranker"])],
    "B 2 x g6.2xlarge shared": [("g6.2xlarge", 2, ["doc-layout", "reranker"])],
    "C 2 x g5.xlarge shared": [("g5.xlarge", 2, ["doc-layout", "reranker"])],
    "D 2 x g6e.xlarge shared": [("g6e.xlarge", 2, ["doc-layout", "reranker"])],
    "E 2 x inf2.xlarge shared": [("inf2.xlarge", 2, ["doc-layout", "reranker"])],
    "F split: 2 x g6.xlarge layout + 2 x inf2.xlarge reranker": [("g6.xlarge", 2, ["doc-layout"]),
                                                                 ("inf2.xlarge", 2, ["reranker"])],
}


def plan(t=None):
    t = t or Tiers(BATCH5)
    rows = {k: check(v, t) for k, v in LAYOUTS.items()}
    # today's node also carries eval-batch; it is a single node, which is today's accepted risk
    rows["today: 1 x g6.12xlarge (all pods)"]["failures"] = [f for f in rows["today: 1 x g6.12xlarge (all pods)"]["failures"]
                                                             if "fewer than 2" not in f]
    passing = {k: v for k, v in rows.items() if not v["failures"] and not k.startswith("today")}
    best = min(passing, key=lambda k: passing[k]["usd"])
    ev = eval_batch(t)
    today = rows["today: 1 x g6.12xlarge (all pods)"]["usd"]
    return {"rows": rows, "best": best, "eval": ev, "today_usd": today,
            "new_usd": rows[best]["usd"] + ev["usd"], "saving_usd": today - rows[best]["usd"] - ev["usd"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = plan()
    if a.json:
        print(json.dumps({k: v for k, v in r.items() if k != "rows"}, indent=2, default=str))
        return r
    print("Serving layouts for doc-layout + reranker, EC2 us-east-1 2026-12-10, peak with one instance lost.\n")
    for k, v in r["rows"].items():
        status = "ok" if not v["failures"] else "FAIL " + "; ".join(v["failures"][:2])
        print(f"  {k:<58}${v['usd']:>8,.0f}/month  {status}")
    print(f"\n  eval-batch on its own g6.xlarge, bf16 batch 32: {r['eval']['hours_per_day']:.1f} h/day, "
          f"${r['eval']['usd']:,.0f}/month")
    print(f"  chosen: {r['best']} + eval-batch = ${r['new_usd']:,.0f}/month against ${r['today_usd']:,.0f} today; "
          f"saves ${r['saving_usd']:,.0f}/month")
    return r


if __name__ == "__main__":
    main()
