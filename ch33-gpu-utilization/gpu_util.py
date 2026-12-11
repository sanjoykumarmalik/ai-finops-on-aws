#!/usr/bin/env python3
"""Three GPU utilization metrics and the one CompanyASaaSProd manages to. Chapter 33.

For each GPU pod on CompanyASaaSProd's EKS node (g6.12xlarge, 4 x NVIDIA L4 with 58 SMs each; Chapter 13), a
simple kernel model predicts what the monitoring stack would show:

  GPU_UTIL      DCGM_FI_DEV_GPU_UTIL, the nvidia-smi number, and Container Insights pod_gpu_utilization:
                share of time ANY kernel runs = min(1, arrivals per GPU x batch time / batch size)
  SM_ACTIVE     DCGM_FI_PROF_SM_ACTIVE: share of time a warp is resident, averaged over SMs
                = GPU_UTIL x share of SMs one batch fills
  TENSOR_ACTIVE DCGM_FI_PROF_PIPE_TENSOR_ACTIVE and pod_gpu_tensor_core_utilization
                = SM_ACTIVE x tensor share of the precision (fp32 runs few tensor instructions)

and the metric CompanyASaaSProd manages to (Formula 33.1):

  SLO capacity used = work done per second / work per second the allocated GPUs can do at the latency SLO
                      with the best configuration found in the load test
  USD per 1,000 units = allocated GPU cost / units done x 1,000

Batch time model: t(b) = t0 + t1 x b milliseconds. A batch is admitted only if 2 x t(b) <= SLO (one batch
waiting plus one running). All kernel constants are [ILLUSTRATIVE]; replace them with Lab 33.1 output.
Node price [MEASURED]: EC2 g6.12xlarge USD 4.6016/h, us-east-1, 2026-12-10. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
import companyasaasprod_traffic as lt  # noqa: E402
from tiered_prices import BATCH5, Tiers  # noqa: E402

SMS = 58             # streaming multiprocessors on one NVIDIA L4
PEAK_FACTOR = 3.3    # Chapter 24 traffic shape: weekday peak hour / mean hour
TENSOR_SHARE = {"fp32": 0.04, "bf16": 0.45}

PODS = {
    # units per month, GPUs requested, hours a day the pod runs, SLO per unit, today's config, best config
    "doc-layout": {"unit": "page", "monthly": 3_000_000, "gpus": 2, "hours_per_day": 24, "slo_ms": 1500,
                   "sms_per_item": 20,
                   "today": {"precision": "fp32", "batch": 1, "t0": 30, "t1": 65},
                   "best": {"precision": "bf16", "batch": None, "t0": 30, "t1": 22}},
    "reranker": {"unit": "question", "monthly": 180_000, "gpus": 1, "hours_per_day": 24, "slo_ms": 300,
                 "sms_per_item": 58,          # one question = 20 passages, already fills the GPU
                 "today": {"precision": "bf16", "batch": 1, "t0": 5, "t1": 40},
                 "best": {"precision": "bf16", "batch": None, "t0": 5, "t1": 40}},
    "eval-batch": {"unit": "item", "monthly": 400_000 * 30.4, "gpus": 1, "hours_per_day": 6, "slo_ms": None,
                   "sms_per_item": 23,
                   "today": {"precision": "fp32", "batch": 1, "t0": 4, "t1": 50},
                   "best": {"precision": "bf16", "batch": 32, "t0": 4, "t1": 16}},
}


def batch_ms(cfg, b):
    return cfg["t0"] + cfg["t1"] * b


def best_batch(pod, cfg):
    if cfg["batch"]:
        return cfg["batch"]
    b = 1
    while 2 * batch_ms(cfg, b + 1) <= pod["slo_ms"] and b < 256:
        b += 1
    return b


def capacity_per_gpu(pod, cfg):
    """Units per second one GPU can do at the SLO with this configuration."""
    b = best_batch(pod, cfg)
    return b / (batch_ms(cfg, b) / 1000)


def gpu_hour_usd(t=None):
    t = t or Tiers(BATCH5)
    return t.unit("AmazonEC2", "BoxUsage:g6.12xlarge") / 4


def metrics(name, pod, cfg_key="today", load="mean", t=None):
    cfg = pod[cfg_key]
    b = cfg["batch"] or 1
    run_hours = pod["hours_per_day"] * 30.4 if pod["hours_per_day"] < 24 else lt.HOURS
    rate = pod["monthly"] / (run_hours * 3600) / pod["gpus"]          # units per second per GPU while running
    if load == "peak" and pod["hours_per_day"] == 24:
        rate *= PEAK_FACTOR
    gpu_util = min(1.0, rate * batch_ms(cfg, b) / 1000 / b)
    sm_active = gpu_util * min(1.0, b * pod["sms_per_item"] / SMS)
    tensor = sm_active * TENSOR_SHARE[cfg["precision"]]
    best_cap = capacity_per_gpu(pod, pod["best"]) if pod["slo_ms"] else pod["best"]["batch"] / (batch_ms(pod["best"], pod["best"]["batch"]) / 1000)
    slo_capacity_used = rate / best_cap
    usd = pod["gpus"] * gpu_hour_usd(t) * run_hours if pod["hours_per_day"] == 24 else pod["gpus"] * gpu_hour_usd(t) * lt.HOURS
    return {"pod": name, "gpu_util": gpu_util, "sm_active": sm_active, "tensor_active": tensor,
            "slo_capacity_used": slo_capacity_used, "usd_month": usd, "usd_per_1k": usd / pod["monthly"] * 1000,
            "floor_usd_per_1k": gpu_hour_usd(t) / (best_cap * 3600) * 1000, "best_capacity_per_gpu": best_cap}


def verdict(r, peak_target=(0.40, 0.70)):
    """Formula 33.2: the gates. Busy first, then efficiency while busy, then the managed band at peak."""
    if r["gpu_util"] < 0.30:
        return "idle: consolidate or move (Chapter 34)"
    if r["sm_active"] / r["gpu_util"] < 0.5:
        return "busy but inefficient: batch, precision, kernel"
    if r["slo_capacity_used"] > peak_target[1]:
        return "above band: add capacity before the SLO breaks"
    return "in band"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t = Tiers(BATCH5)
    rows = [metrics(n, p, t=t) for n, p in PODS.items()]
    if a.json:
        print(json.dumps(rows, indent=2))
        return rows
    print(f"g6.12xlarge node, GPU-hour USD {gpu_hour_usd(t):.4f} (USD 4.6016 / 4). Monthly mean while running. "
          "Kernel model [ILLUSTRATIVE].\n")
    print(f"  {'pod':<11}{'GPU_UTIL':>9}{'SM_ACT':>8}{'TENSOR':>8}{'SLO cap used':>14}{'USD/month':>11}"
          f"{'USD/1k units':>14}{'floor/1k':>10}  verdict")
    for r in rows:
        print(f"  {r['pod']:<11}{r['gpu_util']:>9.1%}{r['sm_active']:>8.1%}{r['tensor_active']:>8.1%}"
              f"{r['slo_capacity_used']:>14.1%}{r['usd_month']:>11,.0f}{r['usd_per_1k']:>14.4f}{r['floor_usd_per_1k']:>10.5f}  {verdict(r)}")
    return rows


if __name__ == "__main__":
    main()
