# Chapter 51. FinOps Governance for AI

> **Field decision.** Who can approve a new model or a capacity commitment?

## 51.1 Governance has a cost on both sides

Every approval step exists to stop a wrong decision, and every approval step delays a right one. AI work makes the trade sharper than most cloud work, for two reasons.

- **The cheap decisions are frequent and reversible.** A new model goes behind a routing flag, a canary takes 5 percent, and a rollback takes minutes. Holding these for a weekly review board costs real savings: [Chapter 25](25-model-selection-and-routing.md)'s Haiku 5.5 parity case saves USD 9,800 a month, or USD 327 a day of waiting.
- **The expensive decisions are rare and irreversible.** Provisioned Throughput, Capacity Blocks and Savings Plans cannot be cancelled. [Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md) found that Provisioned Throughput for one Nova Lite model unit costs USD 22,082 a month for six months, as insurance rather than a discount.

Good governance sends each decision to the cheapest approver who can catch it when it is wrong.

## 51.2 Formula 51.1: choosing the approver

```
expected cost(tier) = P(tier lets a wrong decision through) × exposure  +  wait days(tier) × value per day
approver            = the tier with the lowest expected cost
```

- **Exposure** is what a wrong decision costs before it can be reversed.
  - For a reversible change, it is the loss until Chapters 47 and 49 detect it and someone rolls it back.
  - For a commitment, it is the share likely to go unused, or all of it when the commitment is insurance.
- **Value per day** is what waiting costs: the saving or capacity the decision brings.

CompanyASaaSProd's four tiers [ILLUSTRATIVE] differ in how often they let a wrong decision through and in how long they take:

| Tier | P(wrong passes) | Wait |
|---|---|---|
| feature owner | 0.20 | half a day |
| architecture review | 0.10 | 5 days (weekly board) |
| FinOps and finance | 0.05 | 7 days |
| CFO | 0.04 | 12 days |

## 51.3 Worked example: CompanyASaaSProd's decision rights

[`governance.py`](../ch51-governance/governance.py) applies Formula 51.1 to six decisions this book has already made, with exposures and values from their chapters:

```bash
python3 ch51-governance/governance.py
```

```
Formula 51.1: expected cost of each approver tier, USD [ILLUSTRATIVE tiers]

  decision                                            feature owner  architecture review  FinOps and finance    CFO   approver
  canary a new on-demand model at 5%                            135                  210                 240    384   feature owner
  promote a model to 100% after its canary passed               764                1,935               2,439  4,044   feature owner
  raise an agent turn cap                                        39                   67                  78    127   feature owner
  buy a 3-year Compute Savings Plan, USD 0.56/h                 885                  490                 290    296   FinOps and finance
  buy a 5-day Capacity Block for training                     5,300                3,600               2,700  3,440   FinOps and finance
  buy 6-month Provisioned Throughput, one model unit         26,498               13,249               6,625  5,300   CFO
```

(Columns condensed for print.)

Three patterns:

1. **Every reversible decision belongs to the feature owner.** This holds even for promoting a model to all traffic, which is worth USD 9,800 a month. The guardrails are what make that safe: the canary, [Chapter 43](43-evaluation-economics.md)'s judge, [Chapter 47](47-anomaly-detection.md)'s token alarms and [Chapter 49](49-showback.md)'s digest. The owner's approval is only as good as the checklist behind it (section 51.4).
2. **Commitments go to FinOps and finance,** whose lower error rate is worth a week of waiting when the decision cannot be undone.
3. **The CFO wins only when nothing is lost by waiting and the exposure is large,** like Provisioned Throughput.

The Capacity Block shows a tension. Its USD 26,000 is above the USD 25,000 CFO threshold promised in Chapters 21 and 48, but blocks are time-critical: offers come and go, and a training schedule slips a day for each day of waiting. CompanyASaaSProd resolves it with an **envelope**. Each year the CFO approves a maximum total for Capacity Blocks and training plans, and FinOps approves each purchase within it in a day. The CFO's judgement applies once, to the envelope, and the purchase waits only for FinOps.

### The decision-rights matrix

| Decision | Approver | Required before approval |
|---|---|---|
| New model in canary (≤ 5%, on-demand) | feature owner | model approval checklist (51.4) |
| Model to 100% of a feature | feature owner | canary passed its stop rule ([Chapter 43](43-evaluation-economics.md)) |
| Caps, budgets and quotas within policy | feature owner | [Chapter 48](48-budgets-and-guardrails-on-spend.md) table updated |
| Savings Plan or Reserved Instance ≤ USD 25,000 committed | FinOps and finance | Formula 36.1 coverage check on the driver forecast ([Chapter 46](46-forecasting-ai-spend.md)) |
| Any commitment > USD 25,000 | CFO, then FinOps | same, plus the decision log entry |
| Capacity Blocks and training plans | FinOps, within the CFO's annual envelope | [Chapter 21](21-large-scale-training-capacity.md) schedule |
| Production block levels, SCP changes | FinOps and platform | [Chapter 48](48-budgets-and-guardrails-on-spend.md)'s Formula 48.1 |
| Pricing and plan changes | product and finance | Query 50.1 margins |

Only one role can carry out the purchases: [Chapter 48](48-budgets-and-guardrails-on-spend.md)'s SCP denies them to everyone except `finops-commitment-purchaser`.

## 51.4 Policy as code: the model approval checklist

A feature owner can approve a model only when the pipeline shows these items are done. `model_gate.check_model()` checks each one mechanically and returns what is missing:

1. **Price rows** in the pricing snapshot for us-east-1 ([Chapter 6](06-pricing-data-you-can-reproduce.md)). No price, no cost model.
2. **A paired evaluation report** ([Chapter 22](22-cost-of-experimentation-and-evaluation.md)) and **a canary plan** with a judge and a stop rule ([Chapter 43](43-evaluation-economics.md)).
3. **Token alarms** for input and output tokens ([Chapter 47](47-anomaly-detection.md)).
4. **A routing entry with a rollback model** ([Chapter 25](25-model-selection-and-routing.md)).
5. **A US-geography inference profile,** or an explicit regional exception ([Chapter 29](29-cross-region-inference-and-region-economics.md)).
6. **A decision-log entry** with the expected unit-cost effect ([Chapter 46](46-forecasting-ai-spend.md)).
7. **Security sign-off** on the provider's terms, for third-party models.
8. **Inclusion in the approved-models SCP** (below).

The last item is enforcement, not documentation. `approved_scp()` builds an SCP that denies `bedrock:InvokeModel` and `InvokeModelWithResponseStream` on anything not in the approved list. The list covers both the foundation-model ARNs in any Region and the US inference-profile ARNs, because Bedrock authorizes a profile call against both. For CompanyASaaSProd's six approved models, the SCP is 945 characters, well under the 5,120-character SCP quota.

Two details matter.

- **Batch jobs are not in the SCP.** `CreateModelInvocationJob` is authorized against the job as well as the model, so a `NotResource` list of models would deny every batch job. The batch service role's own IAM policy names the models instead ([Chapter 28](28-batch-inference.md)).
- **Other model resources are denied too.** `InvokeModel` can also target provisioned models, custom model deployments, imported models and prompt routers. CompanyASaaSProd uses none of them; if you do, add their ARNs to the list.
- **Application inference profiles** ([Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)'s per-tenant tags) are allowed by pattern, on the assumption that Bedrock also checks the model they resolve to. That assumption is [UNTESTED]; test it in the sandbox OU before production.

## 51.5 The decision log

[Chapter 46](46-forecasting-ai-spend.md) needed a decision log to forecast; [Chapter 49](49-showback.md)'s digest asks owners to name one when a unit cost moves. The log is a table: decision ID, feature, owner, effective date, expected unit-cost multiplier and review date.

Query 51.1 checks whether each decision did what its entry said. It compares the feature's CPSO in the four weeks after the decision with the four weeks before, and flags entries that miss by more than 10 percent. A missed estimate is not a failure. It is how estimates improve, and a forecast built on wrong multipliers inherits the error.

## 51.6 Review cadences

| Cadence | Review | Owner | Input |
|---|---|---|---|
| weekly | unit-cost exceptions | feature owners | Query 49.1 digest |
| monthly | tenant margins, forecast error, unattributed | FinOps, finance | Queries 45.1, 46.1, 50.1 |
| monthly | decision log accuracy | FinOps | Query 51.1 |
| quarterly | commitments and block levels | FinOps, CFO | [Chapter 36](36-commitments-for-ai-compute.md), Query 48.1 |
| every 6 months, or on a price change | model re-approval | feature owners | checklist 51.4, [Chapter 6](06-pricing-data-you-can-reproduce.md) price diff |

## 51.7 The decision

The answer to the field decision: **the feature owner approves new models and reversible changes, behind a machine-checked approval checklist and an approved-models SCP. FinOps and finance approve commitments. The CFO approves commitments above USD 25,000, and approves an annual envelope for time-critical capacity that FinOps then spends against.**

## 51.8 Prove it in production

```sql
-- excerpt; full query in ch51-governance/sql/51-01-decision-log-accuracy.sql
SELECT d.decision_id, d.feature, d.owner, d.expected_multiplier,
       ROUND(s.after_cpso / s.before_cpso, 3) AS realized_multiplier,
       ROUND(s.after_cpso / s.before_cpso / d.expected_multiplier - 1, 3) AS miss,
       CASE WHEN s.weeks_after < 4 THEN 'too early'
            WHEN abs(s.after_cpso / s.before_cpso / d.expected_multiplier - 1) > ${tolerance} THEN 'review'
            ELSE 'as expected' END AS status
FROM d JOIN s ON s.decision_id = d.decision_id ORDER BY d.week0;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

Measure governance itself by two numbers:

- **days from request to approval,** by tier, which tests the wait times in Formula 51.1;
- **decisions reversed or flagged,** by tier, which tests the error rates.

If owner-approved models are rolled back much more often than 20 percent of the time, the checklist is missing an item.

## 51.9 Lab 51.1: Enforce the approved-models list in the sandbox OU

### Prerequisites

- The management account of an organization with SCPs enabled.
- A sandbox OU, here `ou-sbx1-sandbox1`.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch51-governance/iam-policy-lab-51-1.json`](../ch51-governance/iam-policy-lab-51-1.json) allows:

- `organizations:CreatePolicy` only for SCPs;
- attaching, updating, describing, detaching and deleting SCPs, on the sandbox OU only.

### Execution

```python
import boto3, model_gate as mg
approved = ["us.anthropic.claude-haiku-4-5-20251001-v1:0", "us.amazon.nova-lite-v1:0",
            "us.anthropic.claude-sonnet-5-5", "us.anthropic.claude-haiku-5-5",
            "amazon.titan-embed-text-v2:0", "amazon.rerank-v1:0"]
scp = mg.approved_scp(approved)
print(len(scp), "characters")
print(mg.attach(boto3.client("organizations"), scp, "ou-sbx1-sandbox1"))
```

Then, from a sandbox account, call `converse` on an unapproved model and on an approved one.

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
945 characters
p-abcd1234
# from the sandbox: unapproved model -> AccessDeniedException ... with an explicit deny in a service control policy
#                   approved model   -> a normal response
```

### Cost exposure

Organizations and SCPs are free. The two test `converse` calls cost a fraction of a cent.

### Cleanup

Detach and delete the policy (`detach_policy`, `delete_policy`), unless you are keeping it in the sandbox OU.

## 51.10 Verification checklist

- [ ] Each kind of decision has a named approver, chosen by exposure, reversibility and the cost of waiting.
- [ ] Reversible decisions are approved by owners, behind a machine-checked checklist.
- [ ] An SCP enforces the approved-models list, tested in a sandbox OU first.
- [ ] Commitment purchases are possible only through one role, and above the threshold only with CFO approval or within an envelope.
- [ ] The decision log is complete, and Query 51.1 reviews its accuracy monthly.
- [ ] Approval times and reversal rates are measured by tier.
