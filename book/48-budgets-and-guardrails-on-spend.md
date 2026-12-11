# Chapter 48. Budgets and Guardrails on Spend

> **Field decision.** Which limits stop spend automatically, and which only alert?

## 48.1 Every stop is also an outage

[Chapter 47](47-anomaly-detection.md) decided how fast CompanyASaaSProd must *see* each anomaly. This chapter decides where a machine should *stop* spend without waiting for a person.

An automatic stop has a cost that alerts do not have: it stops legitimate work in its scope until someone lifts it. That is true when the stop is right, not only when it is wrong. The scope of a stop decides that cost:

- a per-task budget stops one agent task;
- a per-tenant quota stops, or defers, one tenant;
- an account-level Bedrock block stops every feature of every tenant in the account.

AWS now offers limits at each of those scopes. The table lists what each one does when it is reached, as documented on 2026-12-10.

| Limit | Scope | When reached | Delay |
|---|---|---|---|
| Bedrock service quotas (tokens and requests per minute) | account × model | throttles | immediate |
| Per-task budget and turn cap ([Chapter 42](42-controlling-agent-loops.md)) | one agent task | stops, escalates to a person | immediate |
| Per-tenant token quota in CompanyASaaSProd's gateway | one tenant | defers to batch, or alerts | immediate |
| AI cost budget, account level, blocking on | linked accounts | denies all new Bedrock inference | minutes |
| Budget action `APPLY_IAM_POLICY` / `APPLY_SCP_POLICY` / `RUN_SSM_DOCUMENTS` | role, account, EC2 or RDS instances | applies the policy or stops the instances | hours (Budgets data refresh) |
| AI cost budget for users, groups or IAM principals (preview) | each principal | alerts only | minutes |
| AWS Budgets cost budget without actions | any filter | alerts only | hours |
| Cost Anomaly Detection | service, account, tag | alerts only | up to 24 hours |
| SCP denying commitment purchases | organization | prevents | immediate |

### What the Bedrock block does

An account-level AI cost budget can block Bedrock when its spend reaches **100 percent** of the amount. You create it in the management account. AWS Budgets then keeps one SCP, tagged `budgets:managed`, attached to the linked accounts in the budget, or to the organization root if the budget names none. At the limit it changes the SCP to deny:

- `bedrock:InvokeModel*`, which covers `Converse` and `ConverseStream`;
- `bedrock:CreateModelInvocationJob`;
- `bedrock-mantle:CreateInference`.

Five properties of the block shape the decision.

1. **It stops every new Bedrock inference in the account,** including inference that the budget does not count, such as requests not priced by token.
2. **It does not stop work that already started:** running batch jobs and Provisioned Throughput continue.
3. **It lifts only when a new period starts (00:00 UTC for a daily budget) or when someone raises the amount above the current spend.** For CompanyASaaSProd, raising the amount means FinOps acting in the management account.
4. **It does not apply to the management account,** because SCPs never do. Bedrock spend there still counts toward the budget.
5. **It is only available on a budget that covers all Bedrock models with no filter except linked accounts.** Budgets for users and groups send alerts and never block. Amazon Bedrock gateway spend limits, which can block, throttle or fall back per user or group, were in gated preview on the pricing date and are not used in this book.

Budget pricing: monitoring budgets are free, and so are the first two action-enabled budgets in an account. Each one after that costs USD 0.10 a day. The blocking AI cost budget counts as action-enabled.

## 48.2 Formula 48.1: the value of an automatic stop

```
V(k) = Σ over anomalies a, response cases c:
         freq_a × p_c × [ rate_a × (t_human,c − t_stop) − outage_h × unblock_h ]     only when t_stop < t_human,c
     − false stops(k) × outage_h × unblock_h

t_stop    = headroom(k) ÷ rate_a + notification delay
t_human,c = when a person would have stopped the anomaly anyway (Chapter 47's detection + response),
            capped by the anomaly's natural duration
```

A limit set at k times a normal day fires only once the excess has used up the headroom, (k − 1) times a normal day. If a person would already have stopped the anomaly by then, the limit never fires and adds nothing.

The person's response is not one number. CompanyASaaSProd uses three cases [ILLUSTRATIVE]:

| Case | Probability | Stopped after |
|---|---|---|
| staffed hours | 0.45 | 0.75 hours (token alarm plus response) |
| night, paged | 0.45 | 3.25 hours |
| page missed | 0.10 | 12 hours |

## 48.3 Worked example: should production block itself?

[`spend_limits.py`](../ch48-budgets/spend_limits.py) prices an hour with Bedrock blocked in CompanyASaaSProd's production account [ILLUSTRATIVE unit costs]:

```bash
python3 ch48-budgets/spend_limits.py
```

```
Cost of one hour with Bedrock blocked in production [ILLUSTRATIVE unit costs]
  CompanyB SLA credits               $     411
  assistant questions to support     $     848
  agent exceptions to people         $     888
  total                              $   2,147   x 1.5 h to lift = $3,220 per stop
```

Only CompanyB's 30-minute SLA is breached by an hour of delay. Other tenants have 4 business hours, and their invoices wait in the queue. Unanswered assistant questions become support tickets at USD 4. Exceptions that the agent cannot take go to an AP specialist at USD 12.

Then it applies Formula 48.1 to [Chapter 47](47-anomaly-detection.md)'s four Bedrock anomalies at five budget levels:

```
Formula 48.1: annual value of blocking production at k x a normal day (USD 457)
      k          leaked key         retry storm    agent loop storm        routing slip         false stops     total
    1.5                 670                -560                -642              -1,511             -45,084   -47,127
      2                 625                -605                   0              -1,637             -12,881   -14,498
      3                 533                   0                   0                -236              -1,610    -1,313
      5                 679                   0                   0                   0                -161       518
     10                 428                   0                   0                   0                   0       428
```

Read the table from the right.

- **False stops dominate at low levels.** A legitimate day reaches 1.5 times a normal day about 14 times a year at CompanyASaaSProd: month-end close, a tenant's catch-up import. Each such day would cost USD 3,220 of outage. These frequencies are [ILLUSTRATIVE]; Query 48.1 measures yours.
- **Slow anomalies lose money when blocked.** A retry storm at USD 55 an hour costs less in the hours before someone acts than the outage the block causes. People should stop them, not the budget.
- **Only the leaked key is worth a block,** and only as insurance for the night and the missed page. At 3 times a normal day, the block fires within 0.55 hours, even in staffed hours when on call would have stopped it 12 minutes later. It then costs an outage for nothing. At 5 times it fires after 0.93 hours, by when staffed-hours on call has already acted.

The best level is 5 times a normal day, worth USD 518 a year. That is small, and it should be. A production block is a catastrophe limit, not a cost control.

### Sandboxes and tenants

The same formula gives very different answers when the outage is cheap.

```
Sandbox accounts, block at 100% of USD 500/month: $7,740 a year for 6 accounts
Tenant quota at 1.5x: Standard plan $592 a year, CompanyB $-5,983
```

- **Sandbox accounts:** a blocked experiment costs one engineer about four hours (USD 90 an hour), and nobody watches a sandbox over a weekend. Blocking at the monthly budget pays.
- **Standard-plan tenants:** when a tenant passes 1.5 times its contracted daily tokens, CompanyASaaSProd's gateway sends its new extraction requests to the batch queue ([Chapter 28](28-batch-inference.md)). Deferring costs nothing inside a 4-business-hour SLA, and batch costs half as much.
- **CompanyB:** a deferral breaches its 30-minute SLA on every legitimate invoice until the account team lifts the quota. CompanyB's quota therefore alerts and never defers.

[`tenant_quota.py`](../ch48-budgets/tenant_quota.py) implements the gateway rule: it alerts once a day at 120 percent, defers Standard-plan work above 150 percent, and resets at 00:00 UTC, the same moment the AI cost budgets reset.

## 48.4 Commitments: stop before, not after

Spend limits act after spending starts. Commitments cannot be undone once bought: Savings Plans, Capacity Blocks, Reserved Instances, SageMaker training plans and Bedrock Provisioned Throughput with a term. [Chapter 36](36-commitments-for-ai-compute.md) showed a commitment bought before right-sizing would have cost USD 1,146 a month *more* than on-demand.

CompanyASaaSProd therefore prevents these purchases outright, except through one role. [`scp-commitment-approval.json`](../ch48-budgets/scp-commitment-approval.json) denies the five purchase actions to every principal except `finops-commitment-purchaser`, which can be assumed only through the approval workflow of Chapter 51. Every purchase needs approval; one over USD 25,000 in total commitment also needs the CFO.

One gap: SCPs do not apply to the management account, and Savings Plans are often bought there. Remove the purchase actions from every management-account role except the purchaser, with an IAM policy or a permissions boundary.

## 48.5 The decision

The answer to the field decision: **a limit should stop spend automatically when the outage it causes in its scope is cheaper than the spend it prevents. In practice, stops pay at narrow scopes and in sandboxes. At account scope in production, only a catastrophe limit pays, and everything else should alert.**

CompanyASaaSProd's limits:

| Scope | Limit | Action |
|---|---|---|
| Agent task | USD 0.85 and the turn cap ([Chapter 42](42-controlling-agent-loops.md)) | stop, escalate to a person |
| Standard-plan tenant | 1.5 × contracted daily tokens | defer to batch |
| Enterprise tenant | 1.2 × contracted daily tokens | alert account team |
| Agent IAM role | per-principal AI cost budget, USD 60 a day | alert (preview; cannot block) |
| Production account | AI cost budget at 150% of a normal day ([Chapter 47](47-anomaly-detection.md)) | alert |
| Production account | AI cost budget at 5 × a normal day, USD 2,285 | **block** |
| Sandbox accounts | AI cost budget, USD 500 a month each | **block** |
| Model × account | Bedrock service quotas sized to peak ([Chapter 26](26-prompt-and-output-token-budgets.md)) | throttle |
| Organization | SCP on commitment purchases | prevent; approval only |

That makes seven blocking budgets in the payer account: production and one for each of the six sandbox accounts. Two are free; the other five cost USD 0.50 a day, or USD 183 a year, against USD 7,740 a year of value from the sandbox blocks.

## 48.6 Prove it in production

Query 48.1 measures the input that decides the block level: how often each account's daily Bedrock token spend has reached 1.5, 2, 3 and 5 times its trailing 28-day mean.

```sql
-- excerpt; full query in ch48-budgets/sql/48-01-daily-budget-fit.sql
SELECT account_id, COUNT(*) AS days_scored, ROUND(MAX(cost / baseline), 2) AS worst_ratio,
       SUM(CASE WHEN cost >= 1.5 * baseline THEN 1 ELSE 0 END) AS at_1_5x,
       SUM(CASE WHEN cost >= 2 * baseline THEN 1 ELSE 0 END) AS at_2x,
       SUM(CASE WHEN cost >= 3 * baseline THEN 1 ELSE 0 END) AS at_3x,
       SUM(CASE WHEN cost >= 5 * baseline THEN 1 ELSE 0 END) AS at_5x
FROM base WHERE days >= 14 GROUP BY 1 ORDER BY 1;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

Days that crossed a level for a real anomaly are true stops; subtract them, and the rest is `FALSE_STOPS` in [`spend_limits.py`](../ch48-budgets/spend_limits.py). Rerun it quarterly: if month-end grows, the block level must grow with it.

After a block fires, `DescribeBudgetActionHistories` records it. Each one gets a review: was it true, how long did it take to lift, and did the outage cost what the model assumed?

## 48.7 Lab 48.1: The production catastrophe block and a per-principal budget

### Prerequisites

- Access to the organization's management account, with all features and SCPs enabled.
- The `AWSServiceRoleForBudgetsActionExecution` service-linked role (the console creates it when blocking is first turned on).
- An SNS topic whose access policy allows `budgets.amazonaws.com` to publish.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch48-budgets/iam-policy-lab-48-1.json`](../ch48-budgets/iam-policy-lab-48-1.json) allows, in the payer account `999988887777`:

- `budgets:ModifyBudget`, `ViewBudget` and `DescribeBudgetActionsForBudget` on budgets named `companyasaasprod-ai-*`;
- the create, describe, delete and history actions on those budgets' actions;
- `iam:PassRole` on the service-linked role, only to `budgets.amazonaws.com`.

Accounts that still use the legacy billing permissions also need `aws-portal:ModifyBilling`. The IAM action for `DescribeBudgetSpendForPrincipal` was not in the Service Authorization Reference on the pricing date; the policy assumes `budgets:ViewBudget` covers it [UNTESTED].

### Execution

```python
import boto3, budget_setup as bs
b = boto3.client("budgets", region_name="us-east-1")
payer, prod = "999988887777", "222233334444"
topic = "arn:aws:sns:us-east-1:999988887777:companyasaasprod-finops-alerts"
bs.ai_budget(b, payer, "companyasaasprod-ai-prod-alert", 685, [prod], topic)           # 150% of USD 457
bs.ai_budget(b, payer, "companyasaasprod-ai-prod-block", 2285, [prod], topic, alert_percents=(60, 100))
print(bs.block_bedrock(b, payer, "companyasaasprod-ai-prod-block", topic))
bs.principal_budget(b, payer, "companyasaasprod-ai-agent", 60, [prod],
                    ["arn:aws:iam::222233334444:role/companyasaasprod-agent"], topic)
print(bs.principal_status(b, payer, "arn:aws:iam::222233334444:role/companyasaasprod-agent"))
```

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS. The `FilterExpression` that the console writes for "Bedrock: Inference Model (Token)" is [UNTESTED]: create one AI cost budget in the console, read it with `describe_budget`, and copy its filter if it differs.

### Expected output [SIMULATED OUTPUT]

```
a1b2c3d4-0000-1111-2222-333344445555
{'companyasaasprod-ai-agent': (41.27, 60.0, 'WITHIN_LIMIT')}
```

### Cost exposure

The blocking budget is one action-enabled budget; the first two in an account are free, then USD 0.10 a day each. The other budgets are free. The lab makes no Bedrock calls.

Risk exposure: the block is live the moment it is created. Test it first on a sandbox account with a USD 1 daily budget, and confirm that an `InvokeModel` call fails with `AccessDeniedException` once spend passes it.

### Cleanup

Delete the budget action, then the budgets. AWS Budgets detaches and deletes its managed SCP when blocking is turned off. In production, keep them.

## 48.8 Verification checklist

- [ ] Every limit is listed with its scope and with what it does when reached: stop, defer, throttle or alert.
- [ ] Each automatic stop has a priced outage (Formula 48.1) and a named person who can lift it, with the access to do so.
- [ ] Production blocks only at a catastrophe level, set from Query 48.1's history of legitimate peaks.
- [ ] Sandbox accounts block at their budget.
- [ ] Tenant quotas defer where the SLA allows and alert where it does not.
- [ ] Commitment purchases are prevented except through an approved role, including in the management account.
- [ ] Each fired block is reviewed.
