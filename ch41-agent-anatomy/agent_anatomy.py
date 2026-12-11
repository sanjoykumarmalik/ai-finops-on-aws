#!/usr/bin/env python3
"""The cost of one exception handled by an agent, and when a fixed workflow is cheaper. Chapter 41.

Formula 41.1 (one agent task of n model turns, turn i = 1..n):
  tokens(i)   = prefix x cache_read + (payload + (i-1) x (tool_result + output)) x input + output x output_price
  per turn    = tokens(i) + gateway call + tool Lambda + short-term memory events + spans/logs
  per task    = sum of turns + runtime vCPU (active seconds only) + runtime memory (session lifetime)
                + long-term memory retrieval and storage
Because the conversation grows every turn, token cost is quadratic in n: a task of 2n turns costs more than
twice a task of n turns. Expected cost uses the heavy-tailed step distribution, not the mean.

Formula 41.2 (total cost per exception for a path):
  total = automation + (1 - resolved - wrong) x human cost + wrong x cost of a wrong resolution
  CPSO  = total / (1 - wrong)            (every exception is resolved in the end; wrong ones are failures)

Prices: batch3 (Lambda), batch4 (Claude Haiku 4.5), batch6 (AgentCore, Step Functions) snapshots and the
CloudWatch Logs ingestion row [MEASURED]. Profiles: common/companyasaasprod_agent.py [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
import companyasaasprod_agent as la  # noqa: E402
from pricing_lookup import PriceBook  # noqa: E402
from tiered_prices import BATCH4, BATCH6, SNAPSHOT, Tiers  # noqa: E402

HAIKU = "Claude Haiku 4.5"
FM = "AmazonBedrockFoundationModels"
AC = "AmazonBedrockAgentCore"
WF_LLM = (2_000, 300)          # one model call in a workflow step: input, output tokens


def prices():
    t3, t4, t6 = Tiers(SNAPSHOT), Tiers(BATCH4), Tiers(BATCH6)
    cw = PriceBook("common/pricing/prices-us-east-1-2026-12-10.json")
    return {
        "in": t4.unit(FM, "USE1-MP:USE1_InputTokenCount-Units", HAIKU),
        "out": t4.unit(FM, "USE1-MP:USE1_OutputTokenCount-Units", HAIKU),
        "cache_read": t4.unit(FM, "USE1-MP:USE1_CacheReadInputTokenCount-Units", HAIKU),
        "vcpu_h": t6.unit(AC, "USE1-Runtime:Consumption-based:vCPU-v2"),
        "gb_h": t6.unit(AC, "USE1-Runtime:Consumption-based:Memory-v2"),
        "gateway": t6.unit(AC, "USE1-Gateway:Consumption-based:API-Invocations"),
        "stm_gb": t6.unit(AC, "USE1-Memory:Consumption-based:STM-Ingest"),
        "ltm_retrieval": t6.unit(AC, "USE1-Memory:Consumption-based:Long-Term-Memory-Retrieval"),
        "ltm_record_month": t6.unit(AC, "USE1-Memory:Consumption-based:Long-Term-Memory-Storage:Built-in-memory"),
        "transition": t6.unit("AmazonStates", "USE1-StateTransition"),
        "lambda_gb_s": t3.unit("AWSLambda", "Lambda-GB-Second-ARM"),
        "lambda_req": t3.unit("AWSLambda", "Request"),
        "logs_gb": cw.per_unit("AmazonCloudWatch", "USE1-DataProcessing-Bytes"),
    }


def turn(p, i):
    """Cost components of model turn i (1-based)."""
    s = la.STEP
    uncached = s["payload_tokens"] + (i - 1) * (s["tool_result_tokens"] + s["output_tokens"])
    return {
        "model input": uncached * p["in"],
        "model cached prefix": s["prefix_tokens"] * p["cache_read"],
        "model output": s["output_tokens"] * p["out"],
        "gateway + tool Lambda": p["gateway"] + s["lambda_gb_s_per_tool"] * p["lambda_gb_s"] + p["lambda_req"],
        "memory (short-term events)": s["stm_events_per_step"] * 12 / 1e6 * p["stm_gb"],   # 12 KB billing minimum
        "observability (spans, logs)": s["span_kb_per_step"] / 1e6 * p["logs_gb"],
    }


def task(p, n, stop_session=True):
    """Cost components of one agent task of n turns."""
    s, se = la.STEP, la.SESSION
    out = {}
    for i in range(1, n + 1):
        for k, v in turn(p, i).items():
            out[k] = out.get(k, 0.0) + v
    wall = n * (s["llm_seconds"] + s["tool_seconds"])
    gb_s = wall * s["memory_gb"]
    if not stop_session:      # idle until the timeout: full memory until v2 reclaims it, then the minimum
        gb_s += se["v2_reclaim_s"] * s["memory_gb"] + (se["idle_timeout_s"] - se["v2_reclaim_s"]) * se["min_memory_gb"]
    out["runtime vCPU"] = wall * s["cpu_active_share"] * s["vcpus"] / 3600 * p["vcpu_h"]
    out["runtime memory"] = gb_s / 3600 * p["gb_h"]
    out["memory (long-term)"] = (se["ltm_retrievals"] * p["ltm_retrieval"]
                                 + se["ltm_records_written"] * se["ltm_retention_months"] * p["ltm_record_month"])
    return out


def expected_agent(p, mean_steps, stop_session=True, seed=41):
    """Expected cost components per task over the heavy-tailed step distribution."""
    samples = la.step_samples(mean_steps, seed=seed)
    cache = {}
    tot = {}
    for n in samples:
        if n not in cache:
            cache[n] = task(p, n, stop_session)
        for k, v in cache[n].items():
            tot[k] = tot.get(k, 0.0) + v
    return {k: v / len(samples) for k, v in tot.items()}


def workflow(p, c):
    return (c["wf_steps"] * p["transition"]
            + c["wf_steps"] / 2 * (la.STEP["lambda_gb_s_per_tool"] * p["lambda_gb_s"] + p["lambda_req"])
            + c["wf_llm"] * (WF_LLM[0] * p["in"] + WF_LLM[1] * p["out"]))


def paths(p, c, stop_session=True):
    """Formula 41.2 for each path of one category: {path: (automation, total, wrong, cpso)}."""
    def result(auto, resolved, wrong):
        total = auto + (1 - resolved - wrong) * la.HUMAN_COST + wrong * la.WRONG_COST
        return {"automation": auto, "total": total, "wrong": wrong, "resolved": resolved, "cpso": total / (1 - wrong)}

    wf = workflow(p, c)
    ag = sum(expected_agent(p, c["ag_steps"], stop_session).values())
    out = {"human": result(wf if c.get("human_only") else 0.0, 0.0, 0.0)}
    if c.get("human_only"):
        return out
    out["workflow"] = result(wf, c["wf_resolve"], c["wf_wrong"])
    out["agent"] = result(ag, c["ag_resolve"], c["ag_wrong"])
    left = 1 - c["wf_resolve"] - c["wf_wrong"]
    ag_res = sum(expected_agent(p, c["ag_steps"] * 1.3, stop_session).values())     # residual cases run longer
    out["workflow, then agent"] = result(wf + left * ag_res, c["wf_resolve"] + left * c["ag_on_residual"],
                                         c["wf_wrong"] + left * c["ag_wrong"])
    return out


def today(p):
    """CompanyASaaSProd today: the agent takes every exception, sessions end by idle timeout."""
    agent_spend, total = 0.0, 0.0
    for name, c in la.CATEGORIES.items():
        n = la.MONTHLY * c["share"]
        a = sum(expected_agent(p, c["ag_steps"], stop_session=False).values())
        agent_spend += n * a
        res, wrong = (0.0, 0.0) if c.get("human_only") else (c["ag_resolve"], c["ag_wrong"])
        total += n * (a + (1 - res - wrong) * la.HUMAN_COST + wrong * la.WRONG_COST)
    return {"agent_spend": agent_spend, "total": total}


def decide(p):
    rows, spend, total, correct = [], 0.0, 0.0, 0.0
    for name, c in la.CATEGORIES.items():
        ps = paths(p, c)
        best = min(ps, key=lambda k: ps[k]["cpso"])
        n = la.MONTHLY * c["share"]
        spend += n * ps[best]["automation"]
        total += n * ps[best]["total"]
        correct += n * (1 - ps[best]["wrong"])
        rows.append((name, best, ps))
    return {"rows": rows, "automation_spend": spend, "total": total, "cpso": total / correct}


def main():
    p = prices()
    print("Exception agent (Claude Haiku 4.5 on AgentCore Runtime v2); prices us-east-1 2026-12-10 [MEASURED];")
    print("volumes and rates [ILLUSTRATIVE].\n")
    print("One task of 9 turns, by component (Formula 41.1):")
    t = task(p, 9)
    for k, v in sorted(t.items(), key=lambda kv: -kv[1]):
        print(f"  {k:30s} ${v:.5f}  {v / sum(t.values()):6.1%}")
    print(f"  {'total':30s} ${sum(t.values()):.5f}")
    t9, t18 = sum(task(p, 9).values()), sum(task(p, 18).values())
    print(f"  18 turns cost ${t18:.4f} = {t18 / t9:.2f}x 9 turns; leaving the session to time out adds "
          f"${sum(task(p, 9, False).values()) - t9:.5f}")
    c = la.CATEGORIES["missing_po"]
    mean_cost = sum(task(p, c["ag_steps"]).values())
    exp_cost = sum(expected_agent(p, c["ag_steps"]).values())
    print(f"  missing_po: cost at mean steps ${mean_cost:.4f}; expected over the step distribution ${exp_cost:.4f}\n")

    print("Per category, Formula 41.2 (USD per exception; CPSO per correctly resolved exception):")
    print(f"  {'category':15s} {'path':21s} {'automation':>10s} {'resolved':>8s} {'wrong':>6s} {'total':>7s} {'CPSO':>7s}")
    d = decide(p)
    for name, best, ps in d["rows"]:
        for k, r in ps.items():
            mark = "  <- choose" if k == best else ""
            print(f"  {name:15s} {k:21s} {r['automation']:10.4f} {r['resolved']:8.1%} {r['wrong']:6.2%} "
                  f"{r['total']:7.3f} {r['cpso']:7.3f}{mark}")
    now = today(p)
    print(f"\nToday (agent on every exception, sessions time out): AgentCore + model spend ${now['agent_spend']:,.0f}/month "
          f"(Chapter 5 placeholder $3,240); total incl. people and errors ${now['total']:,.0f}/month")
    print(f"Chosen paths: automation spend ${d['automation_spend']:,.0f}/month; total ${d['total']:,.0f}/month; "
          f"CPSO ${d['cpso']:.3f} per correctly resolved exception")
    base_correct = sum(la.MONTHLY * c["share"] * (1 - (0 if c.get("human_only") else c["ag_wrong"]))
                       for c in la.CATEGORIES.values())
    print(f"Today's CPSO ${now['total'] / base_correct:.3f}; saving ${now['total'] - d['total']:,.0f}/month")
    return d


if __name__ == "__main__":
    main()
