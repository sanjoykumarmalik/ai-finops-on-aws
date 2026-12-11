# Chapter 43. Evaluation Economics

> **Field decision.** How much of production traffic do we evaluate, and with what?

## 43.1 Every CPSO has a quality term

Every decision in Chapters 38 to 42 depended on a quality measurement:

- [Chapter 40](40-retrieval-quality-versus-cost.md) chose a retrieval configuration with a margin of 1.3 points over the answer-quality SLO.
- [Chapter 41](41-the-cost-anatomy-of-agents.md) routed exceptions on wrong-resolution rates.
- [Chapter 42](42-controlling-agent-loops.md) pruned agent history on the assumption that a summary loses nothing.

Every one of these needs evidence from production, and evidence costs money. Spend too little and CompanyASaaSProd cannot tell a regression from noise. Spend too much and evaluation costs more than the system it watches.

Four methods are available on AWS. Each has a different cost structure:

| Method | What it costs, us-east-1, 2026-12-10 | Notes |
|---|---|---|
| **Human review** | Specialist time (CompanyASaaSProd: USD 45 an hour, about USD 1.50 for a 2-minute answer check) plus, with a Bedrock human-based evaluation job, USD 0.21 per completed task [pricing page] | The reference standard; slow; does not scale |
| **LLM-as-a-judge** (Converse, or a Bedrock model evaluation job) | The judge model's on-demand token prices; algorithmic metrics in evaluation jobs are free [pricing page] | Cheap; must be calibrated against humans |
| **AgentCore Evaluations** (built-in evaluators on agent traces; online sampling) | Pricing page: USD 0.50 per 1,000 orchestration tasks (one per evaluator per evaluation) + USD 0.20 per 1M input and USD 1.00 per 1M output tokens. Price List: USD 2.40 per 1M input and USD 12.00 per 1M output tokens (`BuiltIn-Input:Tier1`, `BuiltIn-Output:Tier1`) | The two sources differ by 10 times; see 43.4 |
| **Downstream outcome signals** | Free: data CompanyASaaSProd already has, such as an ERP reversal of a posted resolution | Late and incomplete; needs calibration |

## 43.2 Three formulas

**Formula 43.1, sample size for a monitored rate.** To know a rate *p* within ± *h* at 95 percent confidence:

```
n = 1.96² × p(1 − p) / h²
```

Answer quality around 0.86, within ± 1 point, needs 4,626 judged answers a month. That figure does not depend on traffic volume. It is the same at 180,000 questions as at 18 million.

**Formula 43.2, an imperfect judge.** A judge has a sensitivity *Se* (it passes good answers) and a specificity *Sp* (it fails bad ones). Both are measured against human labels on a calibration set. The judge's raw pass rate is biased, but it can be corrected:

```
corrected rate = (judge pass rate + Sp − 1) / (Se + Sp − 1)
variance multiplier = 1 / J²,   J = Se + Sp − 1
```

A judge with J = 0.75 needs 1.78 times the samples of a perfect judge. Each judge's price per sample must be weighed together with its multiplier.

**Formula 43.3, two arms.** To detect a drop of *d* between a canary and control (one-sided α = 0.05, power 0.8):

```
n per arm = (1.645 √(2 p̄ q̄) + 0.842 √(p₁q₁ + p₂q₂))² / d²
```

Detecting a 2-point drop from 0.87 needs 3,722 answers per arm before the judge multiplier.

**Stratification.** One overall rate hides a tenant whose quality collapsed. CompanyASaaSProd monitors four strata: CompanyB, CompanyC, CompanyD and the long tail. Each must be known to ± 3 points. CompanyD asks only 3 percent of questions, so it is oversampled, and the overall estimate is weighted back by each stratum's share.

## 43.3 Worked example: the policy assistant

CompanyASaaSProd measured three candidate judges on its 1,200 human-labeled questions from [Chapter 40](40-retrieval-quality-versus-cost.md) [ILLUSTRATIVE]:

| Judge | Se | Sp | J |
|---|---|---|---|
| Claude Haiku 5.5 | 0.95 | 0.80 | 0.75 |
| Claude Haiku 4.5 | 0.96 | 0.85 | 0.81 |
| Claude Sonnet 5.5 | 0.98 | 0.92 | 0.90 |

A judge call reads about 3,000 tokens: the question, the 2,048-token context from [Chapter 40](40-retrieval-quality-versus-cost.md), the answer, and a rubric. It writes a short verdict. Each judge also needs 100 human-labeled answers a month to keep its Se and Sp current. Those labels are priced at USD 1.71 each (2 minutes of specialist time plus the Bedrock task fee).

```bash
python3 ch43-evaluation/evaluation_economics.py
```

```
Assistant answer quality, monthly, +/-1 pt overall and +/-3 pts per tenant stratum (SLO 0.86):
  method                                    samples traffic  $/sample  $/month
  human only (2 min per answer)               5,003    2.8%   1.71000    8,555
  judge Claude Haiku 5.5                      8,893    4.9%   0.00041      175
  judge Claude Haiku 4.5                      7,625    4.2%   0.00411      202
  judge Claude Sonnet 5.5                     6,178    3.4%   0.00822      222
  judge Claude Haiku 5.5, all traffic       180,000  100.0%   0.00041      245

Chapter 40 canary (detect a 2-point drop, 5% arm):
  Claude Haiku 5.5    6,498 per arm   22 days  judge cost $  5.34
  Claude Haiku 4.5    5,571 per arm   19 days  judge cost $ 45.81
  Claude Sonnet 5.5   4,513 per arm   16 days  judge cost $ 74.23
```

Three findings:

- **Human-only monitoring costs 26 times the assistant.** USD 8,555 a month to watch a system that, after [Chapter 40](40-retrieval-quality-versus-cost.md), costs USD 330.
- **With a cheap judge, people are the cost.** Of the Haiku 5.5 judge's USD 175, USD 171 is the 100 calibration labels. The judge calls cost USD 3.70. That turns the sampling question around. Judging *every* answer costs only USD 70 more than judging 4.9 percent. In exchange, CompanyASaaSProd gets a quality figure for every tenant, including the 412 long-tail tenants that no sample would cover. [Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)'s tenant statement can then report quality next to cost.
- **For a canary, time is money too.** The Sonnet 5.5 judge's higher J reaches a verdict in 16 days rather than 22, at a judge cost of USD 74 rather than USD 5. The [Chapter 40](40-retrieval-quality-versus-cost.md) change saves about USD 13 a day, so six days earlier is worth about USD 80. That just pays for the better judge. CompanyASaaSProd uses Sonnet 5.5 for canaries and Haiku 5.5 for monitoring.

## 43.4 Worked example: the exception agent

The agent's quality metric is its wrong-resolution rate, about 2.5 percent. Precision matters more here than for the assistant. One point of wrong rate on the 18,155 agent-run exceptions a month is worth USD 8,714 a month (each wrong resolution costs USD 60, where a hand-off costs USD 12). CompanyASaaSProd wants the rate within ± 0.5 points.

Rare events are expensive to measure. Formula 43.1 gives 3,746 sessions. A judge of agent traces (Se 0.97, Sp 0.75 on a calibration set [ILLUSTRATIVE]) needs 1.93 times that: 7,227 sessions, or 40 percent of the agent's traffic. An agent trace is also long, about 14,000 tokens.

```
Agent wrong-resolution rate, monthly, +/-0.5 pt (value of 1 pt: $8,714/month):
  AgentCore Evaluations per session, 2 evaluators: page $0.0074, Price List $0.0768 (10.4x)
  human audit only                               3,746  20.6%   4.7100   17,644
  AgentCore Evaluations, pricing page rates      7,227  39.8%   0.0074      289
  AgentCore Evaluations, Price List rates        7,227  39.8%   0.0768      791
  own judge (Claude Haiku 4.5 on the trace)      7,227  39.8%   0.0176      363
  ERP reversals (all tasks, 30-day lag)         18,155 100.0%   0.0000      236
```

Every row except human-only includes 50 specialist audits a month (6 minutes each, USD 236) to keep the judge or the signal honest.

**A note on the price discrepancy.** On 2026-12-10, the AgentCore pricing page and the AWS Price List disagree about Evaluations by a factor of 10. The page bills a per-evaluation orchestration fee and low reasoning-model token rates. The Price List (offer 20261130054844) has only built-in input and output token rows, at much higher rates. This book cannot tell which one the bill will follow, so it shows both and plans with the higher. Query 43.1 settles it in the first month by dividing CUR cost by evaluations run.

**The decision for the agent** uses all three automated methods:

- **ERP reversals on every task** are the monthly wrong-rate figure. They are free and complete, but they arrive 30 days late and catch only 60 percent of wrong resolutions. That recall is itself estimated from the 50 audits.
- **AgentCore Evaluations online, sampling 40 percent of sessions**, gives daily detection. Without it, [Chapter 42](42-controlling-agent-loops.md)'s pruning rollout or a model change would go a month without evidence. It costs USD 53 a month at page rates, or USD 555 at Price List rates.
- **If the bill follows the Price List**, the same sampling with CompanyASaaSProd's own Haiku 4.5 judge costs USD 127, and CompanyASaaSProd switches to it.

## 43.5 The decision

| Target | Method | Share of traffic | USD per month |
|---|---|---|---|
| Assistant, monitoring | Claude Haiku 5.5 judge on every answer, corrected with Formula 43.2 | 100% | 74 |
| Assistant, judge calibration | Specialist labels, stratified across judge verdicts | 100 answers | 171 |
| Assistant, canaries | Claude Sonnet 5.5 judge on both arms | Canary arms | about 74 per canary |
| Agent, monthly rate | ERP reversals, recall calibrated by audits | 100% | 0 |
| Agent, daily detection | AgentCore Evaluations online (GoalSuccessRate, Correctness) | 40% | 53 (page) to 555 (Price List) |
| Agent, audits | Specialist re-checks | 50 sessions | 236 |
| **Total** | | | **534 to 1,036, plus canaries** |

The answer to the field decision: **sample by the cost of a judgment, not by a fixed percentage.**

- Where a judgment costs a fraction of a cent, as for the assistant, judge all traffic. The budget then goes to the human labels that keep the judge honest.
- Where a judgment is expensive, as for agent traces, sample to the precision the decision needs. That precision comes from Formulas 43.1 to 43.3, and the judge's error is priced in through J.
- Use free downstream outcomes wherever they exist.

At USD 534 to 1,036 a month, evaluation costs 6 to 12 percent of the value of one point of agent wrong rate. That is the test to apply. Spend on evaluation in proportion to the value of the decisions it protects, and recheck the ratio when prices or volumes change.

## 43.6 Prove it in production

Query 43.1 divides evaluation cost in CUR by the number of verdicts in CompanyASaaSProd's evaluation results table, per method. The CUR rows are AgentCore Evaluations line items, plus judge-model tokens under the evaluation role's `feature=evaluation` tag.

```sql
-- excerpt; full query in ch43-evaluation/sql/43-01-evaluation-spend.sql
SELECT c.method, ROUND(c.cost_usd, 2) AS cost_usd, i.evaluated,
       ROUND(c.cost_usd / NULLIF(i.evaluated, 0), 5) AS usd_per_item
FROM cost c LEFT JOIN items i ON c.method = i.method ORDER BY cost_usd DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

Read the result as follows:

- About USD 0.0074 per AgentCore session means the pricing page holds.
- About USD 0.077 per session means the Price List holds, and CompanyASaaSProd switches to its own judge.

Judge calls must run under their own IAM role or carry `requestMetadata` `feature=evaluation`. Otherwise evaluation cost lands in the feature it evaluates and inflates that feature's CPSO.

## 43.7 Lab 43.1: Judge, calibrate, and sample agent sessions

### Prerequisites

- Access to Claude Haiku 5.5 through the `us.` inference profile.
- A set of human-labeled answers (at least 200, half of them judged FAIL by the judge).
- For the agent part: an AgentCore Runtime agent sending traces to CloudWatch Logs ([Chapter 41](41-the-cost-anatomy-of-agents.md)), and an evaluation execution role.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch43-evaluation/iam-policy-lab-43-1.json`](../ch43-evaluation/iam-policy-lab-43-1.json) allows four things:

- `bedrock:InvokeModel` on the judge's inference profile.
- `CreateOnlineEvaluationConfig` with a required `feature=evaluation` request tag. The action has no resource type, so it is scoped by tag.
- Get, update and delete on tagged online evaluation configurations.
- `iam:PassRole` for the evaluation role to AgentCore only.

### Execution

```python
import boto3, judge
brt = boto3.client("bedrock-runtime", region_name="us-east-1")
ok, usage = judge.judge_answer(brt, question, context, answer)          # for each sampled answer
se, sp = judge.calibrate(pairs)                                          # (human_pass, judge_pass) pairs
print(judge.estimate(verdicts, se, sp))
ctl = boto3.client("bedrock-agentcore-control", region_name="us-east-1")
judge.create_online_eval(ctl, ROLE_ARN, "/companyasaasprod/exception-agent", "companyasaasprod_exception_agent", 40)
```

The built-in evaluator IDs follow the `Builtin.<Name>` pattern. Confirm `Builtin.GoalSuccessRate` and `Builtin.Correctness` with `ListEvaluators` before you create the configuration.

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
calibration: Se 0.951, Sp 0.802 (n = 300)
{'n': 8893, 'judge_rate': 0.8481, 'corrected': 0.8641, 'low': 0.8542, 'high': 0.8740}
online evaluation config companyasaasprod_exception_agent_eval-abcdefghij ACTIVE, sampling 40%
```

The judge's raw pass rate (0.848) is below the corrected rate (0.864). This judge fails good answers more often than it passes bad ones, so its raw rate is biased low. Reporting the raw rate against a 0.86 SLO would have declared a breach that did not happen.

### Cost exposure

Judging 1,000 answers with Haiku 5.5 costs about USD 0.41. The online evaluation configuration bills per evaluated session: at 40 percent of 100 lab sessions, under USD 3 at either rate. Specialist labeling time is the largest cost.

### Cleanup

Delete the online evaluation configuration with `DeleteOnlineEvaluationConfig`, or lower `samplingPercentage` once the lab ends. Delete the evaluation results log group if it is not kept.

## 43.8 Verification checklist

- [ ] Every quality SLO has a monitoring method, a sample size from Formula 43.1 or 43.3, and a stated precision.
- [ ] Every judge has measured sensitivity and specificity against human labels, refreshed monthly, and its estimates are corrected with Formula 43.2.
- [ ] Samples are stratified so that small tenants and plan tiers are covered.
- [ ] Free downstream outcome signals are used, and their recall is calibrated.
- [ ] Evaluation cost is tagged to its own feature and reconciled per method in CUR (Query 43.1).
- [ ] Evaluation spend is compared with the value of the decisions it protects.
