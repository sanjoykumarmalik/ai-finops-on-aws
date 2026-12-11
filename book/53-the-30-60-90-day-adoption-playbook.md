# Chapter 53. The 30/60/90-Day Adoption Playbook

> **Field decision.** In what order do we do the work, and what must be true at day 30, 60 and 90?

## 53.1 Order is a cost decision

The book has given CompanyASaaSProd more than twenty pieces of work. Some save money directly, like [Chapter 17](17-data-quality-as-a-cost-lever.md)'s data-quality steps or [Chapter 25](25-model-selection-and-routing.md)'s routing. Others save nothing on their own but unlock the rest: CUR, tags, the ledger, a CPSO baseline.

A team cannot do them all at once. The order decides how much is saved inside the first quarter and how soon finance can trust the numbers. That makes the order a cost decision in its own right.

This chapter turns the book into a schedule. Each item has:

- an owner;
- the chapter that defines it;
- an effort, in engineer-weeks [ILLUSTRATIVE];
- the items it depends on;
- the monthly saving that the book found for it (CompanyASaaSProd's numbers; yours will differ).

## 53.2 Formula 53.1: value density with dependencies

```
value density(item) = (own monthly saving + Σ savings of the items it unblocks × 0.5^depth) ÷ effort
schedule: whenever an engineer is free, start the ready item (all dependencies done) with the highest density
```

Foundations get their density from what they unblock. Measured that way, the CPSO baseline is the most valuable item in the book: one week of work that every saving in the book depends on, more than USD 100,000 a month of them, because every later decision is measured against it.

## 53.3 Worked example: CompanyASaaSProd's quarter

[`playbook.py`](../ch53-playbook/playbook.py) schedules the 21 items with a team of four engineers for 13 weeks. It compares three orderings:

- **chapter order**, the order of this book;
- **density**, Formula 53.1;
- **density plus a chargeback lane**: the attribution chain from the ledger to pricing goes first whenever it is ready.

```bash
python3 ch53-playbook/playbook.py
```

```
chapter  order: saved in 90 days USD 77,029; run rate at day 90 USD 56,294/month
density  order: saved in 90 days USD 112,229; run rate at day 90 USD 113,195/month
density + chargeback lane: saved in 90 days USD 102,206; run rate at day 90 USD 112,848/month

Formula 53.1 schedule with the chargeback lane, 4 engineers [ILLUSTRATIVE efforts]:
  by day 30     cur (w1), logging (w1), outcomes (w2), protect (w2), tags (w3), baseline (w3)
  by day 60     agent_controls (w5), eval (w6), ledger (w6), cleaning (w7), gl_async (w8), allocation (w8)
  by day 90     agent_workflow (w10), statements (w10), caching (w10), routing (w11), pricing (w12), showback (w12), rightsize (w13), rag (w13)
  after day 90  commit (w14)
```

Three findings.

1. **Reading the book in order is the slow way to adopt it.** Chapter order reaches a run rate of USD 56,000 a month by day 90. Density reaches USD 113,000, because it starts the data-quality steps, the routing canary and the agent workflow as soon as the baseline exists.
2. **Tenant chargeback needs its own lane.** Density alone finishes the pricing review in week 16, because statements and margins save nothing directly. Giving the FinOps engineer the chain from the ledger to allocation, statements and pricing lands it in week 12. It costs USD 10,000 of savings inside the quarter and almost nothing in run rate. CompanyASaaSProd takes the lane, because [Chapter 50](50-chargeback-and-pricing-ai-features.md) showed two tenants priced below the floor.
3. **Commitments come last.** The Savings Plan waits for right-sizing ([Chapter 36](36-commitments-for-ai-compute.md)), so it lands in week 14. Buying it in week 1 would have locked in the pre-right-sizing fleet.

## 53.4 The playbook

The schedule becomes three phases with owners, deliverables and exit criteria. Owners are teams; the schedule assumes four engineers' worth of parallel work across them.

### Days 1 to 30: see it and protect it

| Week | Deliverable | Owner | Chapter |
|---|---|---|---|
| 1 | CUR 2.0 export to Athena | FinOps | 7 |
| 1 | Bedrock invocation logging with request metadata | platform | 10 |
| 2 | Successful-outcome definitions and outcome events | product, feature owners | 2 |
| 2 | Token alarms, AI cost budgets, Cost Anomaly Detection | FinOps, on call | 47, 48 |
| 3 | Tag policy, account structure, IAM principal data in CUR | platform | 8, 9 |
| 3 | CPSO baseline per feature | FinOps | 3 |

**Exit criteria for day 30:** the CUR export is healthy; the `tenant`, `feature` and `plan` tags are active; invocation logging is on; an anomaly monitor and an AI cost budget exist; and every feature has a CPSO baseline.

Protection comes in week 2 even though Formula 53.1 gives it no density. It is insurance ([Chapter 47](47-anomaly-detection.md)), and its cost is one engineer-week.

### Days 31 to 60: attribute it and take the first savings

| Week | Deliverable | Owner | Chapter |
|---|---|---|---|
| 5 | Agent loop caps, pruning, per-task budget | agent team | 42 |
| 6 | Judge on all assistant traffic and the canary harness | ML platform | 43 |
| 6 | Cost ledger reconciled to the bill | FinOps | 12 |
| 7 | Data-quality steps before extraction | extraction team | 17 |
| 8 | GL classifier on async inference | ML platform | 31 |
| 8 | Activity-based allocation of the shared pool | FinOps | 44 |

**Exit criteria for day 60:** unattributed cost at or below 1 percent; tag coverage of at least 95 percent of AI spend; the first weekly digest sent.

### Days 61 to 90: optimize and charge

| Week | Deliverable | Owner | Chapter |
|---|---|---|---|
| 10 | Workflow-then-agent per exception category | agent team | 41 |
| 10 | Tenant statements reconciled to the cent | FinOps | 45 |
| 10 | Per-tenant prompt caching | extraction team | 27 |
| 11 | Routing policy D through a production canary | extraction team | 25 |
| 12 | Margin per tenant and plan floors | product, finance | 50 |
| 12 | Weekly exception digest | FinOps | 49 |
| 13 | GPU node right-sizing; assistant retrieval settings | ML platform, assistant team | 34, 39, 40 |
| 14 | Savings Plans after right-sizing | FinOps, finance | 36 |

**Exit criteria for day 90:** tenant statements reconcile to the cent; margin is reported for every tenant; the decision log is in use ([Chapter 51](51-finops-governance-for-ai.md)).

From day 90 on, the operating model takes over: the review cadences of [Chapter 51](51-finops-governance-for-ai.md), the worksheet of [Chapter 54](54-the-unit-economics-worksheet.md) and the runbook of Chapter 55.

## 53.5 The decision

The answer to the field decision: **do the foundations that unblock the most savings first, then the savings in order of value density, with one protected lane for the attribution chain that ends in tenant pricing.** Exit criteria are measured, not declared: each phase ends when its checks pass, not when its weeks run out.

## 53.6 Prove it in production

[`readiness.py`](../ch53-playbook/readiness.py) checks the exit criteria. The day-30 criteria come from read-only AWS calls. The later ones come from queries the book already gave, passed in as measured values:

- Query 12.3's reconciliation;
- Query 7.3's tag coverage;
- Query 45.1's statement difference;
- Query 50.1's margins.

Run it weekly. A phase is reached only when all its criteria and every earlier phase's criteria pass, so a later regression (for example, a new account without tags) moves the team back a phase until it is fixed.

## 53.7 Lab 53.1: Check the exit criteria

### Prerequisites

- Read access in the management (payer) account, where the CUR export, cost allocation tags, anomaly monitors and AI cost budgets live.
- Read access in the AI account for Bedrock's logging configuration.
- The measured values from the queries above.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch53-playbook/iam-policy-lab-53-1.json`](../ch53-playbook/iam-policy-lab-53-1.json) allows only read actions:

- `bcm-data-exports:ListExports`;
- `ce:ListCostAllocationTags` and `ce:GetAnomalyMonitors`;
- `bedrock:GetModelInvocationLoggingConfiguration`;
- `budgets:ViewBudget`.

### Execution

```python
import boto3, readiness as rd
payer = "999988887777"
sig = rd.aws_signals(boto3.client("bcm-data-exports", region_name="us-east-1"),
                     boto3.client("ce", region_name="us-east-1"),
                     boto3.client("bedrock", region_name="us-east-1"),     # with AI-account credentials
                     boto3.client("budgets", region_name="us-east-1"), payer)
sig.update({"baseline_features": 3, "unattributed_share": 0.004, "tag_coverage": 0.97, "digests_sent": 2,
            "statement_diff_usd": 0.0, "tenants": 4, "tenants_with_margin": 4, "decisions_logged": 7})
results, reached = rd.evaluate(sig)
print("phase reached: day", reached)
for day, rows in results.items():
    print(day, [name for name, ok in rows if not ok])
```

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
phase reached: day 90
30 []
60 []
90 []
```

### Cost exposure

The calls are read-only and free. No resources are created.

### Cleanup

None.

## 53.8 Verification checklist

- [ ] Every work item has an owner, an effort, its dependencies and its expected saving.
- [ ] Foundations that unblock savings are scheduled first; protection is in place within the first month.
- [ ] The attribution chain to tenant pricing has its own lane.
- [ ] Commitments wait for right-sizing.
- [ ] Exit criteria are checked weekly by script, and a regression moves the phase back.
