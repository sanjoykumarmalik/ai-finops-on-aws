# Chapter 42. Controlling Agent Loops

> **Field decision.** What is the maximum spend an agent may incur on one task?

## 42.1 The tasks that never end

[Chapter 41](41-the-cost-anatomy-of-agents.md) priced agent tasks that end by themselves. CompanyASaaSProd's traces also contain tasks that do not. In these, the agent calls the same tool with the same arguments, gets the same "no receipt found", and tries again. Nothing in the agent stops them except the framework's default limit of 40 iterations, which nobody chose.

After [Chapter 41](41-the-cost-anatomy-of-agents.md)'s routing, the agent runs on 18,155 exceptions a month: the workflow's leftovers in four categories, and every "other" exception. Between 1 and 8 percent of these tasks loop, depending on category [ILLUSTRATIVE, from November traces]. Because each turn re-reads the growing history, a 40-turn task costs USD 0.86, 23 times a 6-turn task. The 4.7 percent of tasks that loop cost USD 736 a month, more than a fifth of the agent's spend.

Four controls are available. Each attacks a different term of Formula 41.1:

| Control | Mechanism | Attacks |
|---|---|---|
| **Loop detector** | Stop when the same tool is called with the same arguments 3 times in the last 6 calls | Loopers, early |
| **History pruning** | Keep the last 4 tool exchanges plus a 300-token running summary | The quadratic history term |
| **Turn cap** | Stop at C turns and escalate to a person | The tail of long tasks, and the loops the detector misses |
| **Per-task budget** | Stop when priced usage reaches B dollars | Everything, including cases nobody anticipated |

All four end the same way. The exception goes to an AP specialist with the agent's notes, so a stopped task is never a lost one. A stop costs the person's USD 12, so the controls trade agent spend against human cost, and the trade must be computed.

## 42.2 Formula 42.1: the cap that minimizes total cost

For each category where the agent runs:

```
needed turns n ~ lognormal(mean, σ = 0.6);   a share L of tasks loop and never resolve
a task finishing at turn n resolves with q(n) and resolves wrongly with w(n); long tasks do worse:
  q(n) = q0 × exp(−0.5 × max(0, n/mean − 1.5))
  w(n) = w0 × (1 + 3 × max(0, n/mean − 1.5))
q0 and w0 are calibrated so that, at today's 40-turn limit, the rates equal Chapter 41's.
agent cost = (1 − L) × E[cost(min(n, C))] + L × cost(turn at which the loop is stopped)
total      = agent cost + unresolved × USD 12 + wrong × USD 60          (Formula 41.2)
```

The shape of q and w comes from the shadow run. Tasks that ran past 1.5 times their category's mean turns resolved less often, and when they did resolve, they were wrong more often. An agent that has been at it too long starts forcing an answer. This is what gives a cap value beyond cost: it stops the agent before its riskiest guesses.

```bash
python3 ch42-agent-controls/agent_controls.py
```

```
Cost of one task by turns, no controls: 6 $0.037, 12 $0.104, 40 $0.864; pruned 40 $0.287
Guarding every turn of a 12-turn task: tool results only +$0.0026, whole prompt +$0.0431

Today (cap 40, no detector, no pruning): agent spend $3,383/month, total incl. people $123,004
  of which loopers: $736/month

category        tasks/mo  cap  $/task resolved total/task vs cap 40 max spend B(C)
duplicate            535   12  0.0305    39.2%      8.118    -0.074          0.237
price_variance     1,490   20  0.0489    44.4%      7.550    -0.061          0.413
missing_po         6,269   40  0.0954    60.0%      6.095    +0.000          0.852
tax_coding         4,460   30  0.0763    54.4%      6.640    -0.038          0.633
other              5,400   40  0.1054    55.0%      6.945    +0.000          0.852

Control by control (monthly, agent-run exceptions):
  loop detector only     agent $  2,819 (   -564)   total $  122,440 (   -564)
  + history pruning      agent $  1,608 ( -1,212)   total $  121,229 ( -1,212)
  + per-category caps    agent $  1,597 (    -11)   total $  120,927 (   -302)

With caps, loop detection and pruning: agent spend $1,597/month (saves $1,786); total $120,927 (saves $2,077)
Single per-task budget for the agent: $0.85 (largest B(C) over categories); no-controls bound at 40 turns $2.37
```

(The "today" figures are [Chapter 41](41-the-cost-anatomy-of-agents.md)'s chosen paths with the loopers added back in. All shares and rates are [ILLUSTRATIVE]; prices are [MEASURED].)

What the run shows:

- **The loop detector and pruning save the money.** Together they cut the agent's spend from USD 3,383 to USD 1,608 a month, 52 percent, without changing a single outcome. Pruning does the most, because it turns the history from quadratic into linear. Its one assumption is that the 300-token summary preserves what the agent needs. That is a quality claim, so CompanyASaaSProd canaries it with [Chapter 43](43-evaluation-economics.md)'s judge before rollout.
- **Caps barely change spend but reduce errors.** For the two short-task categories (duplicates and price variances), the best cap is about 2.5 to 3 times the mean turns: 12 and 20. Beyond that, a finishing task is more likely to be wrong than right. For missing PO and "other", the best cap is today's 40. The long tasks there still resolve often enough to beat the specialist's USD 12. Caps save only USD 11 of AWS spend. The USD 291 more they save is in wrong resolutions avoided.
- **A tight cap is expensive.** At a cap of 16, the missing-PO total rises from USD 6.10 to USD 7.46 per task. Each task the cap cuts off goes to a person at USD 12, which is 100 times the agent's cost. Never set a cap from the agent bill alone.

## 42.3 Guardrails and retries multiply in a loop

[Chapter 30](30-guardrails-security-controls-and-their-cost.md) warned that per-call charges multiply in agent loops. The ERP's free-text fields (supplier notes, email bodies attached to POs) can carry indirect prompt injection, so CompanyASaaSProd checks them. Placement decides the cost:

- **Check only each new tool result** with a standalone prompt-attack check (3 text units × USD 0.00008): USD 0.0026 for a 12-turn task, a 2.5 percent increase.
- **Put an input guardrail on the whole prompt** of every Converse call: USD 0.0431 for the same task, a 41 percent increase. The history is re-checked on every turn, so guardrail cost becomes quadratic too.

Check what is new, once. The same logic applies to retries. A throttled Converse call is re-sent with the full history, so retries cost more on late turns than on early ones. Formula 42.2 includes a 10 percent retry allowance for this.

## 42.4 Formula 42.2: the maximum spend per task

A cap bounds turns, not dollars. The field decision asks for dollars, for three reasons:

- It is the number a budget owner can sign.
- It catches failure modes that a turn cap does not, such as a tool that returns a 50-page document.
- It is what goes into [Chapter 47](47-anomaly-detection.md)'s anomaly thresholds.

The bound must hold in the worst case, not on average:

```
B(C) = (1 + retry allowance) × [ Σ over C turns of
         prefix at the cache-WRITE price (cache miss)
       + (payload + bounded history) at the input price
       + maxTokens at the output price
       + gateway and tool Lambda ]
     + runtime at twice normal latency
with tool results truncated to 1,500 tokens, maxTokens = 512, and pruning keeping 4 exchanges
```

The decision, and the answer to the field decision: **the exception agent may spend at most USD 0.85 on one task.** That is B(40) with pruning. Each category gets its own lower budget from its cap:

| Category | Turn cap | Per-task budget |
|---|---|---|
| Duplicate | 12 | USD 0.24 |
| Price variance | 20 | USD 0.41 |
| Tax and coding | 30 | USD 0.63 |
| Missing PO, other | 40 | USD 0.85 |

Without pruning and truncation, the same 40 turns could cost USD 2.37. The bound is only as good as the size limits that make it finite, so tool-result truncation and `maxTokens` are part of the control.

USD 0.85 is 9 times the expected cost of a missing-PO task. That is the right ratio for a hard limit. It stops runaways without touching the long, legitimate tasks that Formula 42.1 says are still worth finishing. A budget near the mean would cut off the profitable tail.

## 42.5 Enforcement in three layers

1. **In the agent loop (per task).** `budget_guard.TaskBudget` prices every Converse response from its `usage` block (`inputTokens`, `outputTokens`, `cacheReadInputTokens`, `cacheWriteInputTokens`) and every tool call. After each step it checks the budget, the turn cap and the repeat window, and returns an escalation with the reason when any is reached. This is the only layer that knows about one task.
2. **At AgentCore Gateway (per tool, fleet-wide).** `CreateGatewayRateLimit` rules keyed on `toolName` cap requests per minute for the expensive tools. This guards against a *loop storm*: a bad deployment that makes many tasks loop at once, which no per-task budget would catch until the bill.
3. **At the account (per month).** AWS Budgets and Cost Anomaly Detection on the agent's IAM principal (Chapters 47 and 48).

Query 42.1 checks that the first layer works. It reads the agent's per-turn records and reports, per category, the share of spend in looping and long-tail tasks and the number of tasks over budget. The over-budget count should be zero after rollout. If it is not, a task escaped the guard.

```sql
-- excerpt; full query in ch42-agent-controls/sql/42-01-runaway-tasks.sql
SELECT category, COUNT(*) AS tasks, ROUND(AVG(turns), 1) AS mean_turns, MAX(turns) AS max_turns,
       ROUND(SUM(CASE WHEN max_repeats >= 3 THEN usd ELSE 0 END) / SUM(usd), 4) AS share_usd_looping,
       SUM(CASE WHEN usd > ${budget_usd} THEN 1 ELSE 0 END) AS tasks_over_budget
FROM (...) GROUP BY category;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

## 42.6 Lab 42.1: Enforce a per-task budget and a tool backstop

### Prerequisites

- Access to Claude Haiku 4.5 through the `us.` inference profile in us-east-1.
- Optional: an AgentCore Gateway (`companyasaasprod-erp-tools-…`) for the rate limit.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch42-agent-controls/iam-policy-lab-42-1.json`](../ch42-agent-controls/iam-policy-lab-42-1.json) allows two things:

- `bedrock:InvokeModel` on the Haiku 4.5 inference profile and its foundation model in the profile's Regions. Converse uses this action.
- The Gateway rate-limit actions on one gateway.

### Execution

```python
import boto3, budget_guard as bg
brt = boto3.client("bedrock-runtime", region_name="us-east-1")
tools = [{"toolSpec": {"name": "erp_search_receipts",
          "inputSchema": {"json": {"type": "object", "properties": {"po": {"type": "string"}}}}}}]
stub = lambda name, args: "no receipt found"          # a tool that always fails, to provoke a loop
print(bg.run_task(brt, {"exception_id": "E-LAB-1", "po": "PO-77"}, tools, stub, bg.TaskBudget(0.85, 40)))

ctl = boto3.client("bedrock-agentcore-control", region_name="us-east-1")
bg.create_tool_rate_limit(ctl, "GATEWAY_ID", {"erp_search_receipts": 600})
```

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
{'status': 'escalated', 'reason': 'loop: erp_search_receipts called 3 times with the same arguments', 'turns': 3, 'usd': 0.0100}
```

The model may vary its arguments slightly, in which case the loop detector does not fire. The task then stops at the budget or the turn cap instead, and the reason says which. Run it several times and note which limit fires. That is the evidence for whether the repeat window is wide enough.

### Cost exposure

A run costs at most the budget, USD 0.85, and typically about USD 0.01. Gateway rate limits are free.

### Cleanup

Delete the rate-limit rule with `DeleteGatewayRateLimit` if the gateway is not in production use.

## 42.7 Verification checklist

- [ ] Every agent has a per-task dollar budget, derived from a worst-case bound (Formula 42.2), and enforced in the agent loop.
- [ ] Tool results are truncated and `maxTokens` is set, so that the bound is finite.
- [ ] A loop detector stops repeated identical tool calls, and its hits are counted.
- [ ] Conversation history is pruned or summarized, and the effect on quality was measured.
- [ ] Turn caps are set per category from total cost, including people and errors, not from the agent bill.
- [ ] Guardrails check only new content on each turn, not the whole history.
- [ ] Gateway rate limits protect the expensive tools against loop storms.
- [ ] Query 42.1 shows zero tasks over budget each month.
