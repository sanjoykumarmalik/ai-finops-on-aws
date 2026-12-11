#!/usr/bin/env python3
"""Capacity choice for a multi-node training run: on-demand EC2, an EC2 Capacity Block,
or a SageMaker HyperPod cluster. Chapter 21.

The run needs N node-hours at nominal throughput on k nodes. Actual wall-clock hours are
  H = N/k * X + failures * restart_h,   X ~ lognormal(0, sigma)                  (Formula 21.1)
A Capacity Block of D days costs its upfront fee whether or not it is used; instances begin
terminating 30 minutes before the block ends. Hours beyond the block run at an overflow
price (on-demand plus a delay penalty), if capacity can be found.
  expected cost(D) = fee(D) + E[max(0, H - usable(D))] * k * overflow_rate          (Formula 21.2)
Ignoring whole-day granularity, the best block length is the newsvendor quantile
  P(H <= B*) = (overflow_rate - block_rate) / overflow_rate                         (Formula 21.3)

EC2 and SageMaker prices [MEASURED] (batch3 snapshot). Capacity Block prices are set by supply
and demand and are not in the Price List: block_rate is [ILLUSTRATIVE] until you replace it with
an offering's UpfrontFee (find_offerings.py). Throughput, sigma and failure rates [ILLUSTRATIVE].
Status: [TESTED-OFFLINE] (Monte Carlo, fixed seed).
"""
import argparse
import math
import pathlib
import random
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "common"))
from tiered_prices import Tiers  # noqa: E402

RUN = {"name": "8B continued pre-training, 200B tokens",
       "node_hours": 841.0,          # 6 * 8e9 params * 200e9 tokens / (8 x H100 x 989 TFLOP/s x 40% MFU) / 3600
       "nodes": 8, "sigma": 0.20,
       "failures_per_node_day": 0.02,
       "restart_h": {"ec2": 1.5, "hyperpod": 0.3},   # detect, replace node, reload checkpoint
       "delay_penalty_per_node_h": 20.0}


def node_hours(params=8e9, tokens=200e9, gpus=8, peak_flops=989e12, mfu=0.40):
    """Formula 21.0: training FLOPs ~ 6 * parameters * tokens."""
    return 6 * params * tokens / (gpus * peak_flops * mfu) / 3600


def sample_hours(run, restart_h, n=20_000, seed=21):
    rnd = random.Random(seed)
    k = run["nodes"]
    out = []
    for _ in range(n):
        base = run["node_hours"] / k * math.exp(rnd.gauss(0, run["sigma"]))
        lam = run["failures_per_node_day"] * k * base / 24
        fails = sum(1 for _ in range(_poisson(rnd, lam)))
        out.append(base + fails * restart_h)
    return out


def _poisson(rnd, lam):
    l, p, k = math.exp(-lam), 1.0, 0
    while p > l:
        k += 1
        p *= rnd.random()
    return k - 1


def block_option(hours, k, days, block_rate, overflow_rate):
    usable = days * 24 - 0.5
    fee = days * 24 * k * block_rate
    over = [max(0.0, h - usable) for h in hours]
    exp_over = statistics.fmean(over)
    return {"option": f"Capacity Block {days} d", "fixed_usd": fee,
            "expected_usd": fee + exp_over * k * overflow_rate,
            "p_overflow": sum(o > 0 for o in over) / len(over),
            "utilization": statistics.fmean(min(h, usable) for h in hours) / (days * 24)}


def evaluate(t, run=RUN, block_rate_ratio=0.60, days_range=range(4, 9)):
    od = t.unit("AmazonEC2", "BoxUsage:p5.48xlarge")
    hp = t.unit("AmazonSageMaker", "USE1-Cluster:ml.p5.48xlarge")
    block_rate = od * block_rate_ratio
    overflow = od + run["delay_penalty_per_node_h"]
    k = run["nodes"]
    h_ec2 = sample_hours(run, run["restart_h"]["ec2"])
    h_hp = sample_hours(run, run["restart_h"]["hyperpod"])
    rows = [{"option": "EC2 on-demand (if 8 x p5 can be had)", "fixed_usd": 0.0,
             "expected_usd": statistics.fmean(h_ec2) * k * od, "p_overflow": None, "utilization": 1.0},
            {"option": "HyperPod cluster, on-demand", "fixed_usd": 0.0,
             "expected_usd": statistics.fmean(h_hp) * k * hp, "p_overflow": None, "utilization": 1.0}]
    rows += [block_option(h_ec2, k, d, block_rate, overflow) for d in days_range]
    q = (overflow - block_rate) / overflow
    b_star = sorted(h_ec2)[int(q * len(h_ec2))]
    return rows, {"od_rate": od, "hyperpod_rate": hp, "block_rate": block_rate, "overflow_rate": overflow,
                  "critical_ratio": q, "b_star_hours": b_star, "median_hours": statistics.median(h_ec2),
                  "p90_hours": sorted(h_ec2)[int(0.9 * len(h_ec2))]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--block-rate-ratio", type=float, default=0.60,
                    help="Capacity Block effective hourly rate / EC2 on-demand rate [ILLUSTRATIVE]")
    a = ap.parse_args(argv)
    t = Tiers()
    rows, s = evaluate(t, block_rate_ratio=a.block_rate_ratio)
    print(f"{RUN['name']}: {RUN['node_hours']:.0f} node-hours on {RUN['nodes']} x p5.48xlarge "
          f"(Formula 21.0 gives {node_hours():.0f})")
    print(f"EC2 {t.version('AmazonEC2')} on-demand ${s['od_rate']:.2f}/h; HyperPod ${s['hyperpod_rate']:.3f}/h; "
          f"block ${s['block_rate']:.2f}/h [ILLUSTRATIVE]; overflow ${s['overflow_rate']:.2f}/h")
    print(f"Wall-clock hours (EC2): median {s['median_hours']:.0f}, p90 {s['p90_hours']:.0f}; "
          f"critical ratio {s['critical_ratio']:.2f} -> B* {s['b_star_hours']:.0f} h\n")
    print(f"{'option':<38}{'fixed $':>11}{'expected $':>12}{'P(overflow)':>13}{'utilization':>13}")
    for r in rows:
        po = "-" if r["p_overflow"] is None else f"{r['p_overflow']:.0%}"
        print(f"{r['option']:<38}{r['fixed_usd']:>11,.0f}{r['expected_usd']:>12,.0f}{po:>13}{r['utilization']:>12.0%}")
    return rows, s


if __name__ == "__main__":
    main()
