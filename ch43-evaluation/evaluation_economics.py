#!/usr/bin/env python3
"""How much production traffic to evaluate, and with what. Chapter 43.

Formula 43.1 (sample size for a monitored rate p within +/- h at 95 percent confidence):
  n = 1.96^2 x p(1-p) / h^2
Formula 43.2 (an imperfect judge): with sensitivity Se = P(judge says pass | pass) and specificity
  Sp = P(judge says fail | fail), the corrected rate is (p_judge + Sp - 1) / (Se + Sp - 1) and its variance is
  inflated by 1 / J^2, J = Se + Sp - 1. A cheaper, noisier judge needs more samples.
Formula 43.3 (two arms, one-sided alpha 0.05, power 0.8, detect a drop d from p1):
  n per arm = (1.645 sqrt(2 pbar qbar) + 0.842 sqrt(p1 q1 + p2 q2))^2 / d^2
Stratified monitoring: n_s = max(n x share_s, minimum per stratum), weighted back by share.

Prices: batch4 (Claude Haiku 4.5, Haiku 5.5, Sonnet 5.5) and batch6 (AgentCore Evaluations) snapshots
[MEASURED]; Bedrock human-evaluation task fee and AgentCore Evaluations page rates from the pricing pages
(2026-12-10) [MEASURED]. Judge accuracies, token sizes and labor rates [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
import companyasaasprod_rag as lr  # noqa: E402
from tiered_prices import BATCH4, BATCH6, Tiers  # noqa: E402

FM, AC = "AmazonBedrockFoundationModels", "AmazonBedrockAgentCore"
HUMAN_TASK_FEE = 0.21              # Bedrock model evaluation, human-based, per completed task (pricing page)
AC_PAGE = {"task": 0.50 / 1000, "in": 0.20 / 1e6, "out": 1.00 / 1e6}   # AgentCore Evaluations pricing page
SPECIALIST_HOUR = 45.0             # fully loaded AP specialist [ILLUSTRATIVE]; USD 12 per exception = 16 min

# Judges measured on CompanyASaaSProd's 1,200 labeled questions (Chapter 40) [ILLUSTRATIVE]
JUDGES = {"Claude Haiku 5.5": {"se": 0.95, "sp": 0.80},
          "Claude Haiku 4.5": {"se": 0.96, "sp": 0.85},
          "Claude Sonnet 5.5": {"se": 0.98, "sp": 0.92}}
ASSISTANT_JUDGE_TOKENS = (40 + 2_048 + 300 + 600, 150)      # question, 256x8 context, answer, rubric; verdict
STRATA = {"CompanyB (enterprise)": 0.26, "CompanyC (growth)": 0.54, "CompanyD (starter)": 0.03, "long tail": 0.17}   # questions, Chapter 12 data
AGENT = {"tasks": 18_155, "wrong": 0.025, "trace_tokens": 14_000, "verdict_tokens": 400, "evaluators": 2,
         "judge": {"se": 0.97, "sp": 0.75},                 # pass = resolved correctly; fail = wrong
         "reversal_recall": 0.60, "audit_minutes": 6, "loss_per_point": 0.01 * 18_155 * (60 - 12)}


def prices():
    t4, t6 = Tiers(BATCH4), Tiers(BATCH6)
    std = {"Claude Haiku 5.5": "USE1-MP:USE1_{}_tokens_standard-Units", "Claude Sonnet 5.5": "USE1-MP:USE1_{}_tokens_standard-Units"}
    p = {m: (t4.unit(FM, std[m].format("input"), m), t4.unit(FM, std[m].format("output"), m)) for m in std}
    p["Claude Haiku 4.5"] = (t4.unit(FM, "USE1-MP:USE1_InputTokenCount-Units", "Claude Haiku 4.5"),
                             t4.unit(FM, "USE1-MP:USE1_OutputTokenCount-Units", "Claude Haiku 4.5"))
    p["agentcore_list"] = (t6.unit(AC, "USE1-Evaluations:Consumption-based:BuiltIn-Input:Tier1"),
                           t6.unit(AC, "USE1-Evaluations:Consumption-based:BuiltIn-Output:Tier1"))
    return p


def n_ci(p, h, z=1.96):
    return math.ceil(z * z * p * (1 - p) / (h * h))


def inflation(se, sp):
    return 1.0 / (se + sp - 1) ** 2


def corrected(p_judge, se, sp):
    return (p_judge + sp - 1) / (se + sp - 1)


def n_two_arms(p1, d, za=1.645, zb=0.8416):
    p2 = p1 - d
    pbar = (p1 + p2) / 2
    return math.ceil((za * math.sqrt(2 * pbar * (1 - pbar)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / d ** 2)


def stratified(n_total, strata, n_min):
    alloc = {s: max(math.ceil(n_total * w), n_min) for s, w in strata.items()}
    return alloc, sum(alloc.values())


def judge_cost(p, model, tokens):
    pin, pout = p[model]
    return tokens[0] * pin + tokens[1] * pout


def human_cost(minutes, bedrock_fee=True):
    return minutes / 60 * SPECIALIST_HOUR + (HUMAN_TASK_FEE if bedrock_fee else 0.0)


def assistant_plan(p, h=0.01, h_stratum=0.03, calibration=100):
    """Monthly monitoring of answer quality (Chapter 40's SLO 0.86) by method."""
    q, base = 0.86, n_ci(0.86, h)
    n_min = n_ci(q, h_stratum)
    rows = {"human only (2 min per answer)": {"n": stratified(base, STRATA, n_min)[1], "unit": human_cost(2), "fixed": 0.0}}
    for m, acc in JUDGES.items():
        k = inflation(acc["se"], acc["sp"])
        n = stratified(math.ceil(base * k), STRATA, math.ceil(n_min * k))[1]
        rows[f"judge {m}"] = {"n": n, "unit": judge_cost(p, m, ASSISTANT_JUDGE_TOKENS),
                              "fixed": calibration * human_cost(2), "inflation": k}
    rows["judge Claude Haiku 5.5, all traffic"] = {"n": lr.ASSISTANT["questions"],
                                                   "unit": judge_cost(p, "Claude Haiku 5.5", ASSISTANT_JUDGE_TOKENS),
                                                   "fixed": calibration * human_cost(2)}
    for r in rows.values():
        r["usd"] = r["n"] * r["unit"] + r["fixed"]
        r["share"] = r["n"] / lr.ASSISTANT["questions"]
    return rows


def canary(p, d=0.02, arm_per_day=180_000 * 0.05 / 30):
    """Chapter 40's canary: days to detect a 2-point drop, and judge cost, per judge."""
    out = {}
    for m, acc in JUDGES.items():
        n = math.ceil(n_two_arms(0.873, d) * inflation(acc["se"], acc["sp"]))
        out[m] = {"n_per_arm": n, "days": math.ceil(n / arm_per_day), "usd": 2 * n * judge_cost(p, m, ASSISTANT_JUDGE_TOKENS)}
    return out


def agent_plan(p, h=0.005, audits=50):
    """Monthly monitoring of the agent's wrong-resolution rate (Chapter 41) by method."""
    a = AGENT
    k = inflation(a["judge"]["se"], a["judge"]["sp"])
    n_judge = math.ceil(n_ci(a["wrong"], h) * k)
    tin, tout, ev = a["trace_tokens"], a["verdict_tokens"], a["evaluators"]
    page = ev * (AC_PAGE["task"] + tin * AC_PAGE["in"] + tout * AC_PAGE["out"])
    plist = ev * (tin * p["agentcore_list"][0] + tout * p["agentcore_list"][1])
    audit = human_cost(a["audit_minutes"])
    rows = {
        "human audit only": {"n": n_ci(a["wrong"], h), "unit": audit, "fixed": 0.0},
        "AgentCore Evaluations, pricing page rates": {"n": n_judge, "unit": page, "fixed": audits * audit},
        "AgentCore Evaluations, Price List rates": {"n": n_judge, "unit": plist, "fixed": audits * audit},
        "own judge (Claude Haiku 4.5 on the trace)": {"n": n_judge, "unit": judge_cost(p, "Claude Haiku 4.5", (tin, tout)),
                                                      "fixed": audits * audit},
        "ERP reversals (all tasks, 30-day lag)": {"n": a["tasks"], "unit": 0.0, "fixed": audits * audit},
    }
    for r in rows.values():
        r["usd"] = r["n"] * r["unit"] + r["fixed"]
        r["share"] = r["n"] / a["tasks"]
    return rows, {"page": page, "list": plist, "inflation": k}


def main():
    p = prices()
    print("Evaluation economics; prices us-east-1 2026-12-10 [MEASURED]; judge accuracy, sizes, labor [ILLUSTRATIVE]\n")
    print(f"Assistant answer quality, monthly, +/-1 pt overall and +/-3 pts per tenant stratum (SLO 0.86):")
    print(f"  {'method':40s} {'samples':>8s} {'traffic':>7s} {'$/sample':>9s} {'$/month':>8s}")
    for k, r in assistant_plan(p).items():
        print(f"  {k:40s} {r['n']:8,d} {r['share']:7.1%} {r['unit']:9.5f} {r['usd']:8,.0f}")
    print("\nChapter 40 canary (detect a 2-point drop, 5% arm):")
    for m, r in canary(p).items():
        print(f"  {m:18s} {r['n_per_arm']:6,d} per arm  {r['days']:3d} days  judge cost ${r['usd']:6.2f}")
    rows, info = agent_plan(p)
    print(f"\nAgent wrong-resolution rate, monthly, +/-0.5 pt (value of 1 pt: ${AGENT['loss_per_point']:,.0f}/month):")
    print(f"  AgentCore Evaluations per session, {AGENT['evaluators']} evaluators: page ${info['page']:.4f}, "
          f"Price List ${info['list']:.4f} ({info['list'] / info['page']:.1f}x)")
    for k, r in rows.items():
        print(f"  {k:44s} {r['n']:7,d} {r['share']:6.1%} {r['unit']:8.4f} {r['usd']:8,.0f}")


if __name__ == "__main__":
    main()
