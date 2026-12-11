#!/usr/bin/env python3
"""Turn caps, loop detection, history pruning, and the maximum spend per task. Chapter 42.

Chapter 41 priced tasks that end by themselves. CompanyASaaSProd's traces also hold *loopers*: tasks that repeat
the same tool calls and never resolve. Today they run until the framework's 40-turn limit.

Model per agent-run category (Formula 42.1), for a turn cap C:
  need n ~ lognormal(mean, sigma 0.6), uncapped;  share L of tasks are loopers (never resolve)
  a task that finishes at turn n resolves correctly with q(n) and wrongly with w(n); long tasks are worse:
    q(n) = q0 x exp(-0.5 x max(0, n/mean - 1.5)),   w(n) = w0 x (1 + 3 x max(0, n/mean - 1.5))
  q0, w0 calibrated so that, at Chapter 41's 40-turn limit, the category's rates equal Chapter 41's
  agent cost  = (1 - L) x E[cost(min(n, C))] + L x cost(loop stop turn)
  everything not resolved and not wrong goes to a person (USD 12); wrong costs USD 60 (Formula 41.2)
Controls: loop detector (stops a looper at turn 6 with probability 0.8), history pruning (keep the last
4 tool exchanges plus a 300-token summary), guard mode for tool results.

Formula 42.2, maximum spend per task with cap C (a hard bound, not an expectation):
  B(C) = sum over turns of [prefix at cache-write price + bounded history at input price + maxTokens at output price]
         + one throttling retry allowance + runtime and memory at their per-turn worst case
Prices from Chapter 41 [MEASURED]; shares and rates [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch41-agent-anatomy"), str(ROOT / "ch30-guardrails")]
import agent_anatomy as aa  # noqa: E402
import guardrail_cost as gc  # noqa: E402
import companyasaasprod_agent as la  # noqa: E402
from tiered_prices import BATCH4, BATCH6, Tiers  # noqa: E402

LOOP_SHARE = {"duplicate": 0.01, "price_variance": 0.02, "missing_po": 0.04, "tax_coding": 0.03, "other": 0.08}
DETECT = {"turn": 6, "share": 0.80}
PRUNE = {"keep": 4, "summary_tokens": 300}
CAPS = (4, 6, 8, 10, 12, 14, 16, 20, 24, 30, 40, 50, 60)
WORST = {"max_tokens": 512, "tool_result_cap": 1_500, "retry_allowance": 0.10}
CHARS_PER_TOKEN = 4
LATE = {"from": 1.5, "q_decay": 0.5, "w_growth": 3.0}     # shadow run: tasks past 1.5x the mean go worse


def late(n, mean):
    x = max(0.0, n / mean - LATE["from"])
    return math.exp(-LATE["q_decay"] * x), 1 + LATE["w_growth"] * x

# Chapter 41's chosen paths: where the agent runs, on what share of the category, at what mean turns and rates.
def agent_runs():
    out = {}
    for name, c in la.CATEGORIES.items():
        if c.get("human_only"):
            continue
        if name == "other":
            out[name] = {"tasks": la.MONTHLY * c["share"], "mean": c["ag_steps"], "resolve": c["ag_resolve"],
                         "wrong": c["ag_wrong"]}
        else:
            left = 1 - c["wf_resolve"] - c["wf_wrong"]
            out[name] = {"tasks": la.MONTHLY * c["share"] * left, "mean": c["ag_steps"] * 1.3,
                         "resolve": c["ag_on_residual"], "wrong": c["ag_wrong"]}
    return out


def prices():
    p = aa.prices()
    t4, t6 = Tiers(BATCH4), Tiers(BATCH6)
    p["cache_write"] = t4.unit(aa.FM, "USE1-MP:USE1_CacheWriteInputTokenCount-Units", aa.HAIKU)
    p["guard"] = gc.unit_prices(t4)
    return p


def turn_cost(p, i, prune=False, guard="none", sizes=None):
    """Cost of turn i. guard: none | tool_results (prompt-attack check on the new tool result only)
    | full_prompt (an input guardrail with content and prompt-attack filters over the whole uncached prompt)."""
    s = dict(la.STEP, **(sizes or {}))
    exchange = s["tool_result_tokens"] + s["output_tokens"]
    if prune and i - 1 > PRUNE["keep"]:
        uncached = s["payload_tokens"] + PRUNE["keep"] * exchange + PRUNE["summary_tokens"]
    else:
        uncached = s["payload_tokens"] + (i - 1) * exchange
    t = aa.turn(p, i)
    cost = (sum(v for k, v in t.items() if not k.startswith("model"))
            + uncached * p["in"] + s["prefix_tokens"] * p["cache_read"] + s["output_tokens"] * p["out"])
    if guard == "tool_results" and i > 1:
        cost += gc.request_cost(p["guard"], ["check_prompt_attack"], s["tool_result_tokens"] * CHARS_PER_TOKEN)
    elif guard == "full_prompt":
        cost += gc.request_cost(p["guard"], ["content"], uncached * CHARS_PER_TOKEN)
    return cost


def task_cost(p, n, **kw):
    s = la.STEP
    wall = n * (s["llm_seconds"] + s["tool_seconds"])
    runtime = (wall * s["cpu_active_share"] * s["vcpus"] / 3600 * p["vcpu_h"]
               + wall * s["memory_gb"] / 3600 * p["gb_h"])
    se = la.SESSION
    ltm = se["ltm_retrievals"] * p["ltm_retrieval"] + se["ltm_records_written"] * se["ltm_retention_months"] * p["ltm_record_month"]
    return sum(turn_cost(p, i, **kw) for i in range(1, n + 1)) + runtime + ltm


def lognorm_cdf(x, mean, sigma=la.SIGMA):
    mu = math.log(mean) - sigma ** 2 / 2
    return 0.5 * (1 + math.erf((math.log(x) - mu) / (sigma * math.sqrt(2))))


def evaluate(p, run, loop_share, cap, detect=False, prune=False, guard="none", samples=None):
    """Formula 42.1 for one category at one cap. Returns per-task cost, resolved, wrong, total."""
    samples = samples or la.step_samples(run["mean"], cap=10_000)
    m, N = run["mean"], len(samples)
    q40 = sum(late(n, m)[0] for n in samples if n <= 40) / N
    w40 = sum(late(n, m)[1] for n in samples if n <= 40) / N
    q0, w0 = run["resolve"] / ((1 - loop_share) * q40), run["wrong"] / ((1 - loop_share) * w40)
    cache = {}

    def c(n):
        if n not in cache:
            cache[n] = task_cost(p, n, prune=prune, guard=guard)
        return cache[n]
    normal = sum(c(min(n, cap)) for n in samples) / N
    stop = min(cap, DETECT["turn"])
    looper = (DETECT["share"] * c(stop) + (1 - DETECT["share"]) * c(cap)) if detect else c(cap)
    agent = (1 - loop_share) * normal + loop_share * looper
    resolved = (1 - loop_share) * q0 * sum(late(n, m)[0] for n in samples if n <= cap) / N
    wrong = (1 - loop_share) * w0 * sum(late(n, m)[1] for n in samples if n <= cap) / N
    total = agent + (1 - resolved - wrong) * la.HUMAN_COST + wrong * la.WRONG_COST
    return {"cap": cap, "agent": agent, "resolved": resolved, "wrong": wrong, "total": total}


def best_cap(p, run, loop_share, **kw):
    samples = la.step_samples(run["mean"], cap=10_000)
    rows = [evaluate(p, run, loop_share, c, samples=samples, **kw) for c in CAPS]
    return min(rows, key=lambda r: r["total"]), rows


def max_spend(p, cap, prune=True):
    """Formula 42.2: a hard per-task bound for the cap, with worst-case sizes (tool results truncated, maxTokens)."""
    s = la.STEP
    ex = WORST["tool_result_cap"] + WORST["max_tokens"]
    total = 0.0
    for i in range(1, cap + 1):
        hist = min(i - 1, PRUNE["keep"]) * ex + (PRUNE["summary_tokens"] if prune and i - 1 > PRUNE["keep"] else 0) \
            if prune else (i - 1) * ex
        total += (s["prefix_tokens"] * p["cache_write"] + (s["payload_tokens"] + hist) * p["in"]
                  + WORST["max_tokens"] * p["out"])
        total += p["gateway"] + s["lambda_gb_s_per_tool"] * p["lambda_gb_s"] + p["lambda_req"]
    wall = cap * (s["llm_seconds"] + s["tool_seconds"]) * 2          # slow day: twice the normal latency
    total += wall * s["vcpus"] / 3600 * p["vcpu_h"] + wall * s["memory_gb"] / 3600 * p["gb_h"]
    return total * (1 + WORST["retry_allowance"])


def monthly(p, policy):
    """policy: dict category -> kwargs for evaluate (cap, detect, prune, guard)."""
    spend = total = 0.0
    for name, run in agent_runs().items():
        r = evaluate(p, run, LOOP_SHARE[name], **policy[name])
        spend += run["tasks"] * r["agent"]
        total += run["tasks"] * r["total"]
    return spend, total


def main():
    p = prices()
    runs = agent_runs()
    print("Agent loop controls (Chapter 41 paths; prices us-east-1 2026-12-10 [MEASURED]; shares [ILLUSTRATIVE])\n")
    print(f"Cost of one task by turns, no controls: 6 ${task_cost(p, 6):.3f}, 12 ${task_cost(p, 12):.3f}, "
          f"40 ${task_cost(p, 40):.3f}; pruned 40 ${task_cost(p, 40, prune=True):.3f}")
    print(f"Guarding every turn of a 12-turn task: tool results only +${task_cost(p, 12, guard='tool_results') - task_cost(p, 12):.4f}, "
          f"whole prompt +${task_cost(p, 12, guard='full_prompt') - task_cost(p, 12):.4f}\n")
    today = {k: {"cap": 40} for k in runs}
    s0, t0 = monthly(p, today)
    print(f"Today (cap 40, no detector, no pruning): agent spend ${s0:,.0f}/month, total incl. people ${t0:,.0f}")
    print(f"  of which loopers: ${sum(runs[k]['tasks'] * LOOP_SHARE[k] * task_cost(p, 40) for k in runs):,.0f}/month\n")
    print(f"{'category':15s} {'tasks/mo':>8s} {'cap':>4s} {'$/task':>7s} {'resolved':>8s} {'total/task':>10s} "
          f"{'vs cap 40':>9s} {'max spend B(C)':>14s}")
    chosen = {}
    for name, run in runs.items():
        best, rows = best_cap(p, run, LOOP_SHARE[name], detect=True, prune=True)
        at40 = [r for r in rows if r["cap"] == 40][0]
        chosen[name] = {"cap": best["cap"], "detect": True, "prune": True}
        print(f"{name:15s} {run['tasks']:8,.0f} {best['cap']:4d} {best['agent']:7.4f} {best['resolved']:8.1%} "
              f"{best['total']:10.3f} {best['total'] - at40['total']:+9.3f} {max_spend(p, best['cap']):14.3f}")
    s1, t1 = monthly(p, chosen)
    steps = [("loop detector only", {k: {"cap": 40, "detect": True} for k in runs}),
             ("+ history pruning", {k: {"cap": 40, "detect": True, "prune": True} for k in runs}),
             ("+ per-category caps", chosen)]
    print("\nControl by control (monthly, agent-run exceptions):")
    prev_s, prev_t = s0, t0
    for label, pol in steps:
        si, ti = monthly(p, pol)
        print(f"  {label:22s} agent ${si:7,.0f} ({si - prev_s:+7,.0f})   total ${ti:9,.0f} ({ti - prev_t:+7,.0f})")
        prev_s, prev_t = si, ti
    print(f"\nWith caps, loop detection and pruning: agent spend ${s1:,.0f}/month (saves ${s0 - s1:,.0f}); "
          f"total ${t1:,.0f} (saves ${t0 - t1:,.0f})")
    flat = max(max_spend(p, v["cap"]) for v in chosen.values())
    print(f"Single per-task budget for the agent: ${flat:.2f} (largest B(C) over categories); "
          f"no-controls bound at 40 turns ${max_spend(p, 40, prune=False):.2f}")
    return chosen


if __name__ == "__main__":
    main()
