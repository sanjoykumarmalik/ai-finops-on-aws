#!/usr/bin/env python3
"""The 30/60/90-day adoption playbook as a schedule. Chapter 53.

Each work item has an owner, the chapter that defines it, effort in engineer-weeks, the items it depends on, and
the monthly saving it unlocks once it is live (0 for foundations, which unlock other items).
Formula 53.1 (sequencing): among the items whose dependencies are done, start the one with the highest
  value density = (own monthly saving + savings of the items it unblocks, discounted by depth) / effort.
schedule() runs a team of `capacity` engineer-weeks a week for 13 weeks and reports what is live at day 30, 60
and 90, the savings realized inside the 90 days, and the run rate at day 90. Savings are the book's [ILLUSTRATIVE]
chapter results; efforts are [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import heapq

# id: (title, owner, chapter, effort engineer-weeks, monthly saving USD, depends on)
ITEMS = {
    "outcomes": ("Define successful outcomes and emit outcome events", "product + feature owners", 2, 2.0, 0, ()),
    "cur": ("CUR 2.0 export to Athena", "FinOps", 7, 1.0, 0, ()),
    "tags": ("Account structure, tag policy, IAM principal data", "platform", 9, 2.0, 0, ("cur",)),
    "logging": ("Bedrock invocation logging with request metadata", "platform", 10, 1.0, 0, ()),
    "protect": ("Token alarms, AI cost budgets, Cost Anomaly Detection", "FinOps + on call", 47, 1.0, 0, ("cur",)),
    "baseline": ("CPSO baseline per feature", "FinOps", 3, 1.0, 0, ("outcomes", "cur")),
    "ledger": ("Cost ledger reconciled to the bill (unattributed <= 1%)", "FinOps", 12, 3.0, 0,
               ("tags", "logging", "baseline")),
    "cleaning": ("Data-quality steps before extraction", "extraction team", 17, 4.0, 44_191, ("baseline",)),
    "caching": ("Per-tenant prompt caching", "extraction team", 27, 2.0, 5_853, ("ledger",)),
    "agent_controls": ("Agent loop caps, pruning, per-task budget", "agent team", 42, 2.0, 1_775, ("baseline",)),
    "agent_workflow": ("Workflow-then-agent per exception category", "agent team", 41, 5.0, 24_400,
                       ("agent_controls",)),
    "rag": ("Vector store and retrieval settings for the assistant", "assistant team", 39, 3.0, 751, ("baseline",)),
    "eval": ("Judge on all assistant traffic, canary harness", "ML platform", 43, 3.0, 0, ("baseline",)),
    "routing": ("Routing policy D through a production canary", "extraction team", 25, 4.0, 32_501,
                ("eval", "ledger")),
    "gl_async": ("GL classifier to async inference", "ML platform", 31, 2.0, 1_489, ("baseline",)),
    "rightsize": ("Right-size the GPU node", "ML platform", 34, 3.0, 1_888, ("baseline",)),
    "commit": ("Savings Plans after right-sizing", "FinOps + finance", 36, 0.5, 347, ("rightsize",)),
    "allocation": ("Activity-based allocation of the shared pool", "FinOps", 44, 2.0, 0, ("ledger",)),
    "showback": ("Weekly exception digest", "FinOps", 49, 1.0, 0, ("ledger",)),
    "statements": ("Tenant statements reconciled to the cent", "FinOps", 45, 2.0, 0, ("allocation",)),
    "pricing": ("Margin per tenant and plan floors", "product + finance", 50, 2.0, 0, ("statements",)),
}
WEEKS = 13
DEPTH_DISCOUNT = 0.5


def _unblocks(item, seen=None, depth=1):
    seen = set() if seen is None else seen
    v = 0.0
    for k, it in ITEMS.items():
        if item in it[5] and k not in seen:
            seen.add(k)
            v += it[4] * DEPTH_DISCOUNT ** depth + _unblocks(k, seen, depth + 1)
    return v


def density(item):
    it = ITEMS[item]
    return (it[4] + _unblocks(item)) / it[3]


CHARGEBACK_LANE = ("allocation", "statements", "pricing")   # the FinOps engineer's own lane after the ledger


def schedule(capacity=4.0, order="density", first=()):
    """Greedy list scheduling on `capacity` parallel engineer-weeks per week. Items in `first` jump the queue.
    Returns {item: (start, end)} in weeks."""
    done_at, running, plan = {}, [], {}
    remaining = set(ITEMS)
    week, free = 0.0, capacity
    base = (lambda k: -density(k)) if order == "density" else (lambda k: ITEMS[k][2])   # chapter order
    rank = lambda k: (k not in first, base(k))  # noqa: E731
    while remaining or running:
        ready = sorted((k for k in remaining if all(d in done_at for d in ITEMS[k][5])), key=rank)
        for k in ready:
            if free >= 1.0:
                dur = ITEMS[k][3]                       # one engineer per item
                heapq.heappush(running, (week + dur, k))
                plan[k] = (week, week + dur)
                remaining.discard(k)
                free -= 1.0
        if not running:
            break
        end, k = heapq.heappop(running)
        week, free = end, free + 1.0
        done_at[k] = end
    return plan


def savings(plan, horizon_weeks=WEEKS):
    realized = sum(ITEMS[k][4] / 4.33 * max(0.0, horizon_weeks - end) for k, (s, end) in plan.items())
    run_rate = sum(ITEMS[k][4] for k, (s, end) in plan.items() if end <= horizon_weeks)
    return realized, run_rate


def phases(plan):
    out = {30: [], 60: [], 90: [], "later": []}
    for k, (s, end) in sorted(plan.items(), key=lambda kv: kv[1][1]):
        out[30 if end <= 30 / 7 else 60 if end <= 60 / 7 else 90 if end <= WEEKS else "later"].append(k)
    return out


def main():
    for order in ("chapter", "density"):
        p = schedule(order=order)
        r, rr = savings(p)
        print(f"{order:8s} order: saved in 90 days USD {r:,.0f}; run rate at day 90 USD {rr:,.0f}/month")
    p = schedule(first=CHARGEBACK_LANE)
    r, rr = savings(p)
    print(f"density + chargeback lane: saved in 90 days USD {r:,.0f}; run rate at day 90 USD {rr:,.0f}/month")
    print("\nFormula 53.1 schedule with the chargeback lane, 4 engineers [ILLUSTRATIVE efforts]:")
    for ph, ks in phases(p).items():
        label = f"by day {ph}" if ph != "later" else "after day 90"
        print(f"  {label:13s} " + ", ".join(f"{k} (w{p[k][1]:.0f})" for k in ks))


if __name__ == "__main__":
    main()
