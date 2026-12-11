#!/usr/bin/env python3
"""Expected cost and wall-clock time of a training job on on-demand vs Managed Spot Training,
with and without checkpointing. Chapter 20.

Model (Formula 20.3): interruptions arrive as a Poisson process with rate lam per hour of
running time. On an interruption the job loses the work since the last checkpoint (all of it
if it does not checkpoint) and pays a restart overhead r (instance acquisition is not billed;
container start, data download and checkpoint restore are). Checkpointing every c hours adds a
write overhead w per checkpoint. Spot discount d is NOT in the Price List; use the saving
your own jobs report (Formula 20.2) or the 'Savings' figure in the console.
Every rate and overhead below is [ILLUSTRATIVE]. Status: [TESTED-OFFLINE] (Monte Carlo, seed fixed).
"""
import argparse
import random


def simulate(hours, lam, restart_h, ckpt_every_h=None, ckpt_write_h=0.0, trials=20_000, seed=20, max_wait_h=None):
    rnd = random.Random(seed)
    billed, finished = 0.0, 0
    for _ in range(trials):
        done, b, wall = 0.0, 0.0, 0.0
        while done < hours:
            seg_goal = hours - done
            # running time needed for the rest, including checkpoint writes
            if ckpt_every_h:
                n_ckpt = int(seg_goal / ckpt_every_h)
                need = seg_goal + n_ckpt * ckpt_write_h
            else:
                need = seg_goal
            t_int = rnd.expovariate(lam) if lam > 0 else float("inf")
            if t_int >= need:
                b += need
                wall += need
                done = hours
                break
            b += t_int + restart_h
            wall += t_int + restart_h
            if ckpt_every_h:
                cycle = ckpt_every_h + ckpt_write_h
                done += int(t_int / cycle) * ckpt_every_h
            if max_wait_h and wall > max_wait_h:
                break
        billed += b
        finished += done >= hours
    return {"billed_h": billed / trials, "completion": finished / trials}


def compare(hours, price_h, instances, spot_discount, lam, restart_h, ckpt_every_h, ckpt_write_h, max_wait_h=None):
    od = hours * price_h * instances
    lam_job = lam * instances      # any instance reclaimed interrupts the whole job
    plain = simulate(hours, lam_job, restart_h, max_wait_h=max_wait_h)
    ck = simulate(hours, lam_job, restart_h, ckpt_every_h, ckpt_write_h, max_wait_h=max_wait_h)
    k = price_h * instances * (1 - spot_discount)
    return {"on_demand_usd": od,
            "spot_no_ckpt_usd": plain["billed_h"] * k, "spot_no_ckpt_completion": plain["completion"],
            "spot_ckpt_usd": ck["billed_h"] * k, "spot_ckpt_completion": ck["completion"],
            "spot_ckpt_billed_h": ck["billed_h"]}


def warm_pool_compare(trials, trial_h, setup_h, gap_h, keep_alive_h, price_h, instances=1):
    """Sequential trials (an HPO sweep). Without a warm pool every trial pays its billed setup
    (image pull, data download). With one, only the first does, but the pool is billed through
    each gap between trials and for the keep-alive period after the last (Formula 20.4).
    Warm pools cannot be combined with Managed Spot Training."""
    cold = trials * (trial_h + setup_h) * price_h * instances
    gaps = (trials - 1) * min(gap_h, keep_alive_h)
    misses = sum(1 for _ in range(trials - 1) if gap_h > keep_alive_h)
    warm = (trials * trial_h + (1 + misses) * setup_h + gaps + keep_alive_h) * price_h * instances
    return {"cold_usd": cold, "warm_usd": warm, "saving_usd": cold - warm}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=3.0)
    ap.add_argument("--price", type=float, default=1.127, help="on-demand USD/h (ml.g6.xlarge Train)")
    ap.add_argument("--instances", type=int, default=1)
    ap.add_argument("--discount", type=float, default=0.65)
    ap.add_argument("--lam", type=float, default=0.05, help="interruptions per instance per running hour")
    ap.add_argument("--restart", type=float, default=0.10, help="billed hours per restart")
    ap.add_argument("--ckpt-every", type=float, default=0.5)
    ap.add_argument("--ckpt-write", type=float, default=0.01)
    a = ap.parse_args(argv)
    r = compare(a.hours, a.price, a.instances, a.discount, a.lam, a.restart, a.ckpt_every, a.ckpt_write,
                max_wait_h=4 * a.hours)
    for k, v in r.items():
        print(f"{k:<26}{v:>10.3f}")
    w = warm_pool_compare(20, 0.25, 0.08, 0.02, 0.25, a.price, a.instances)
    print("HPO sweep, 20 trials x 15 min, on-demand: cold USD {cold_usd:.2f}, warm pool USD {warm_usd:.2f}".format(**w))


if __name__ == "__main__":
    main()
