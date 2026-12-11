#!/usr/bin/env python3
"""How much of CompanyASaaSProd's AI compute to commit, and with which Savings Plan. Chapter 36.

Formula 36.1 (the commitment level). A Savings Plan with discount d costs (1 - d) x on-demand for every
committed hour, used or not. An extra dollar of on-demand-equivalent commitment pays only if usage reaches
it in more than (1 - d) of the hours. So commit up to the level L where P(hourly usage >= L) = 1 - d.

Formula 36.2 (lock-in). An EC2 Instance Savings Plan applies to one family in one Region; a Compute Savings
Plan to any EC2 family, Region, Fargate and Lambda; a SageMaker AI Savings Plan to SageMaker AI usage. If
the workload leaves the family at month m of a T-month term, the Instance plan strands (T - m) months of
commitment unless other usage in the family absorbs it.

Usage after Chapters 31 to 35 [ILLUSTRATIVE shape, prices MEASURED from the batch5 snapshot]:
  EC2 g6.2xlarge   1 node always + 1 node in 289 weekday business hours (policy P2)
  EC2 g6.xlarge    eval-batch 1.8 h a day
  SageMaker AI     GL classifier, async on 1 x ml.c7i.xlarge always (Chapter 31)
Status: [TESTED-OFFLINE].
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch35-autoscaling")]
import companyasaasprod_traffic as lt  # noqa: E402
import min_capacity as mc  # noqa: E402
from tiered_prices import BATCH5, Tiers  # noqa: E402

CSP, MLSP = "AWSComputeSavingsPlan", "AWSMachineLearningSavingsPlans"


def ec2_hourly_usage(t):
    """On-demand USD per hour for each of the 730 hours (g6 family)."""
    big, small = t.unit("AmazonEC2", "BoxUsage:g6.2xlarge"), t.unit("AmazonEC2", "BoxUsage:g6.xlarge")
    eval_hours = set()
    for day in range(31):
        eval_hours.update({day * 24 + 2, day * 24 + 3})          # 02:00-03:59 nightly, 1.8 h billed as 2 slots
    out = []
    for h in range(lt.HOURS):
        u = big + (big if mc.is_business(h) else 0.0)
        if h in eval_hours:
            u += small * 0.9
        out.append(u)
    return out


def commit_level(hourly, d):
    """Formula 36.1: the largest level reached in at least (1 - d) of hours."""
    s = sorted(hourly, reverse=True)
    k = int((1 - d) * len(s))            # hours that must reach the level
    return s[max(0, k - 1)] if k else 0.0


def evaluate(hourly, od_rate, sp_rate, level_od):
    """Monthly cost with a commitment covering level_od of on-demand-equivalent usage per hour."""
    d = 1 - sp_rate / od_rate
    commit = level_od * (1 - d)                               # SP dollars per hour
    cost = sum(commit + max(0.0, u - level_od) for u in hourly)
    used = sum(min(u, level_od) for u in hourly) / (level_od * len(hourly)) if level_od else 1.0
    return {"discount": d, "commit_per_hour": commit, "monthly": cost, "utilization": used,
            "coverage": sum(min(u, level_od) for u in hourly) / sum(hourly)}


def options(t=None):
    t = t or Tiers(BATCH5)
    hourly = ec2_hourly_usage(t)
    od = t.unit("AmazonEC2", "BoxUsage:g6.2xlarge")
    rows = {"on-demand only": {"monthly": sum(hourly), "term": 0, "flex": "none", "commit_per_hour": 0.0,
                               "discount": 0.0, "utilization": 0.0, "coverage": 0.0, "level_od": 0.0}}
    plans = [("Compute SP 1y no upfront", "1 year No Upfront Compute Savings Plan", 12, "any EC2, Fargate, Lambda"),
             ("Compute SP 3y no upfront", "3 year No Upfront Compute Savings Plan", 36, "any EC2, Fargate, Lambda"),
             ("g6 Instance SP 1y no upfront", "1 year No Upfront g6 EC2 Instance Savings Plan in us-east-1", 12, "g6, us-east-1"),
             ("g6 Instance SP 3y no upfront", "3 year No Upfront g6 EC2 Instance Savings Plan in us-east-1", 36, "g6, us-east-1")]
    for name, plan, term, flex in plans:
        sp = t.savings_plan(CSP, plan, "BoxUsage:g6.2xlarge")
        level = commit_level(hourly, 1 - sp / od)
        r = evaluate(hourly, od, sp, level)
        rows[name] = {**r, "term": term, "flex": flex, "level_od": level}
    return hourly, rows


def stranded(rows, name, move_month):
    """Formula 36.2: net saving over the term if the g6 workload leaves at move_month. A Compute SP keeps
    applying to the replacement compute; an Instance SP strands its commitment."""
    r, base = rows[name], rows["on-demand only"]["monthly"]
    saving = base - r["monthly"]
    term = r["term"]
    if "Compute" in name or move_month >= term:
        return saving * term
    return saving * move_month - r["commit_per_hour"] * lt.HOURS * (term - move_month)


def committed_before_right_sizing(t=None):
    """The Chapter 34 warning: a 1-year g6 Instance SP sized to the old g6.12xlarge (always on), applied to
    today's usage. Instance SPs float across sizes within the family, so the new nodes are covered, but the
    commitment is three times the usage."""
    t = t or Tiers(BATCH5)
    hourly = ec2_hourly_usage(t)
    od_old = t.unit("AmazonEC2", "BoxUsage:g6.12xlarge")
    od, sp = t.unit("AmazonEC2", "BoxUsage:g6.2xlarge"), t.savings_plan(
        CSP, "1 year No Upfront g6 EC2 Instance Savings Plan in us-east-1", "BoxUsage:g6.2xlarge")
    r = evaluate(hourly, od, sp, od_old)
    return {**r, "on_demand_monthly": sum(hourly), "extra_vs_on_demand": r["monthly"] - sum(hourly)}


def sagemaker_option(t=None):
    t = t or Tiers(BATCH5)
    od = t.unit("AmazonSageMaker", "USE1-AsyncInf:ml.c7i.xlarge")
    sp = t.savings_plan(MLSP, "1 year No Upfront SageMaker Savings Plan", "USE1-AsyncInf:ml.c7i.xlarge")
    return {"od_monthly": od * lt.HOURS, "sp_monthly": sp * lt.HOURS, "discount": 1 - sp / od}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t = Tiers(BATCH5)
    hourly, rows = options(t)
    sm = sagemaker_option(t)
    pre = committed_before_right_sizing(t)
    if a.json:
        print(json.dumps({"rows": rows, "sagemaker": sm, "pre_right_sizing": pre}, indent=2))
        return rows, sm
    print(f"g6 family EC2 usage: on-demand ${sum(hourly):,.0f}/month; min ${min(hourly):.4f}/h, max ${max(hourly):.4f}/h\n")
    print(f"  {'option':<30}{'disc':>6}{'level OD $/h':>13}{'commit $/h':>11}{'util':>6}{'cover':>7}{'$/month':>9}"
          f"{'saves':>7}{'net if g6 left at m12':>23}")
    base = rows["on-demand only"]["monthly"]
    for k, r in rows.items():
        moved = "" if k == "on-demand only" else f"{stranded(rows, k, 12):>23,.0f}"
        print(f"  {k:<30}{r['discount']:>6.1%}{r['level_od']:>13.4f}{r['commit_per_hour']:>11.4f}{r['utilization']:>6.0%}"
              f"{r['coverage']:>7.0%}{r['monthly']:>9,.0f}{base - r['monthly']:>7,.0f}{moved}")
    print(f"\n  SageMaker AI Savings Plan 1y no upfront on the GL async ml.c7i.xlarge: {sm['discount']:.1%} off, "
          f"${sm['od_monthly']:,.0f} -> ${sm['sp_monthly']:,.0f}/month")
    print(f"  g6 Instance SP 1y bought for the old g6.12xlarge: commit ${pre['commit_per_hour']:.4f}/h, utilization "
          f"{pre['utilization']:.0%}, ${pre['monthly']:,.0f}/month = ${pre['extra_vs_on_demand']:,.0f} MORE than on-demand")
    return rows, sm


if __name__ == "__main__":
    main()
