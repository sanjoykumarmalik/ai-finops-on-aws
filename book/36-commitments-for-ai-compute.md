# Chapter 36. Commitments for AI Compute

> **Field decision.** How much of our AI compute should be committed?

## 36.1 Commit last

Commitments are the last step in this part of the book on purpose. A Savings Plan discounts whatever you run, including waste. Bought before right-sizing, it turns waste into a contract.

[`commitments.py`](../ch36-commitments/commitments.py) shows what would have happened if CompanyASaaSProd had bought a 1-year g6 EC2 Instance Savings Plan sized to the old g6.12xlarge node, just before [Chapter 34](34-right-sizing-accelerated-instances.md):

```
  g6 Instance SP 1y bought for the old g6.12xlarge: commit $2.9957/h, utilization 31%, $2,187/month = $1,146 MORE than on-demand
```

An EC2 Instance Savings Plan floats across sizes within a family and Region, so the new g6.2xlarge nodes are covered. But the commitment is three times what CompanyASaaSProd now runs, and 69 percent of it is paid for nothing. CompanyASaaSProd would pay USD 1,146 a month more than with no commitment at all, for a year.

So this chapter starts from the usage that Chapters 31 to 35 left behind [ILLUSTRATIVE shape, MEASURED prices]:

- **EC2 g6 family:** one g6.2xlarge always on, a second during the 289 weekday business hours ([Chapter 35](35-autoscaling-and-scale-to-zero.md)'s policy P2), and eval-batch on a g6.xlarge for 1.8 hours a night. On-demand: USD 1,041 a month.
- **SageMaker AI:** the GL classifier on an asynchronous endpoint, one ml.c7i.xlarge always on ([Chapter 31](31-sagemaker-ai-inference-options.md)). On-demand: USD 156 a month.

## 36.2 Three Savings Plans, one formula

Three kinds of Savings Plans apply to AI compute on AWS. Rates come from the Savings Plans section of the AWS Price List, us-east-1, 2026-12-10 (Compute and EC2 Instance offer 20261209234244; Machine Learning offer 20261123212705) [MEASURED].

| Plan | Applies to | g6.2xlarge rate (on-demand USD 0.9776) | Discount |
|---|---|---|---|
| Compute SP, 1 year, no upfront | Any EC2 family and Region, Fargate, Lambda | USD 0.79552 | 18.6% |
| Compute SP, 3 years, no upfront | Same | USD 0.5609 | 42.6% |
| g6 EC2 Instance SP, 1 year, no upfront | g6 family in us-east-1 | USD 0.63642 | 34.9% |
| g6 EC2 Instance SP, 3 years, no upfront | Same | USD 0.44872 | 54.1% |
| SageMaker AI SP, 1 year, no upfront | SageMaker AI instance usage | ml.c7i.xlarge async USD 0.154788 (on-demand 0.214) | 27.7% |

A Savings Plan is a commitment to spend a number of dollars per hour at the plan's rates, used or not. That gives a simple rule for how much to commit.

**Formula 36.1 (the commitment level).** An extra dollar of on-demand-equivalent commitment costs (1 − d) every hour and saves a full dollar only in the hours when usage reaches it. It pays if usage reaches it in more than (1 − d) of hours. So:

```
commit up to the level L where P(hourly on-demand usage ≥ L) = 1 − d
```

The deeper the discount, the further into part-time usage it pays to commit. At 18.6 percent off, a level must be used in 81.4 percent of hours. At 54.1 percent off, 45.9 percent is enough.

## 36.3 Worked example: the g6 family

```bash
python3 ch36-commitments/commitments.py
```

```
g6 family EC2 usage: on-demand $1,041/month; min $0.9776/h, max $1.9552/h

  option                          disc level OD $/h commit $/h  util  cover  $/month  saves  net if g6 left at m12
  on-demand only                  0.0%       0.0000     0.0000    0%     0%    1,041      0
  Compute SP 1y no upfront       18.6%       0.9776     0.7955  100%    69%      908    133                  1,595
  Compute SP 3y no upfront       42.6%       0.9776     0.5609  100%    69%      737    304                 10,951
  g6 Instance SP 1y no upfront   34.9%       0.9776     0.6364  100%    69%      792    249                  2,989
  g6 Instance SP 3y no upfront   54.1%       1.7019     0.7812   78%    93%      643    398                 -8,915

  SageMaker AI Savings Plan 1y no upfront on the GL async ml.c7i.xlarge: 27.7% off, $156 -> $113/month
```

How to read it:

- **Level.** For three of the four plans, Formula 36.1 commits exactly the always-on node (USD 0.9776 an hour on-demand). The business-hours node runs in 40 percent of hours, below their thresholds. The 3-year Instance plan is deep enough (54.1 percent) to commit into the business-hours band as well. Its 78 percent utilization is intentional, not a mistake.
- **Saves.** Ranked by monthly saving, the 3-year g6 Instance plan wins (USD 398 a month), then the 3-year Compute plan (USD 304).
- **Net if g6 left at month 12** (Formula 36.2). Suppose that a year from now the serving moves off the g6 family, for example to a newer instance or, after [Chapter 37](37-self-hosting-versus-bedrock-the-break-even.md), to a managed service. A Compute Savings Plan keeps applying to whatever compute CompanyASaaSProd runs instead. An Instance plan strands its commitment for the rest of the term. Over the term, the 3-year Instance plan goes from best to worst, losing USD 8,915. The 3-year Compute plan still saves USD 10,951.

**Formula 36.2 (lock-in).**

```
net saving (Compute SP)   = monthly saving × term months           (as long as other eligible usage ≥ the commitment)
net saving (Instance SP)  = monthly saving × m − commitment × 730 × (term − m)    if the family is left at month m
```

The Compute SP's safety depends on its condition. CompanyASaaSProd's application tier runs on Fargate and EC2 and spends far more than USD 0.56 an hour at all times [ILLUSTRATIVE]. Check that this is true for you before treating a Compute Savings Plan as risk-free. If your AI compute is your only compute, the two plans carry similar lock-in risk, and the Instance plan's deeper discount wins.

## 36.4 The decision

CompanyASaaSProd commits:

1. **A 3-year, no-upfront Compute Savings Plan at USD 0.5609 an hour.** It covers the always-on g6.2xlarge and saves USD 304 a month (USD 10,951 over the term) whatever the GPU roadmap does. The g6 Instance plan's extra USD 94 a month is not worth the lock-in while [Chapter 37](37-self-hosting-versus-bedrock-the-break-even.md)'s decision is open.
2. **A 1-year, no-upfront SageMaker AI Savings Plan at USD 0.1548 an hour.** It covers the GL classifier's async instance and saves USD 43 a month. The term is one year because the per-tenant GL canary ([Chapter 32](32-multi-tenant-hosting-with-inference-components.md)) may change how the classifier is hosted.
3. **Nothing on the business-hours node or the eval node.** They run in 40 percent and about 8 percent of hours, below every plan's threshold except the 3-year Instance plan's.

Together the two plans take USD 347 a month off a compute bill of USD 1,197. That is 29 percent, a smaller number than Chapters 31 to 35 produced. That ordering is the point of the chapter.

The answer to the field decision: **commit the usage that Formula 36.1 says is reached in more than (1 − d) of hours, after right-sizing, in the most flexible plan whose discount survives your roadmap.**

### What a Savings Plan does not buy: capacity

A Savings Plan lowers the price. It does not guarantee that an instance launches. For CompanyASaaSProd's serving nodes, the risk is an off-hours replacement that cannot launch ([Chapter 35](35-autoscaling-and-scale-to-zero.md)). Two capacity tools exist:

- **On-Demand Capacity Reservations (ODCRs)** hold capacity in one Availability Zone. They are billed at the on-demand rate whether or not an instance runs in them, and Savings Plans discounts apply to them. An ODCR for the always-on node costs nothing extra, because that node is always running in it. An ODCR for the business-hours node would cost its 441 off-hours a month. CompanyASaaSProd watches Karpenter's launch errors for `InsufficientInstanceCapacity`. If any appear, it reserves the always-on node in each of the two Availability Zones it uses.
- **Capacity Blocks for ML** reserve accelerated instances for a fixed future window and are paid up front ([Chapter 21](21-large-scale-training-capacity.md)). They suit training runs and planned bursts, not steady serving.

## 36.5 Watch utilization and coverage

Once the plans exist, two numbers matter every month:

- **Utilization:** the share of the commitment used. Below 100 percent means the plan is too big for today's usage. Expect 100 percent for plans sized by Formula 36.1 at the always-on level.
- **Coverage:** the share of eligible usage that the plans covered, valued at on-demand. Expect about 69 percent for the g6 family under this decision. A jump means usage shrank; a fall means new usage that might justify another plan.

Query 36.1 computes both from the CUR. Utilization uses the `SavingsPlanRecurringFee` rows; coverage compares `pricing_public_on_demand_cost` on `SavingsPlanCoveredUsage` rows with all eligible usage.

```sql
-- excerpt; full query in ch36-commitments/sql/36-01-savings-plan-utilization-coverage.sql
SELECT 'utilization' AS measure, plan_arn AS subject,
       ROUND(used_usd / NULLIF(commitment_usd, 0), 4) AS ratio
FROM util
UNION ALL
SELECT 'coverage', scope,
       ROUND(SUM(CASE WHEN kind = 'SavingsPlanCoveredUsage' THEN od_cost ELSE 0 END) / NULLIF(SUM(od_cost), 0), 4)
FROM scoped GROUP BY 2;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

A Compute Savings Plan applies first to the usage with the highest discount, and that may be outside the g6 family. So the g6 coverage line can move when the application tier's usage changes, even if nothing in AI compute did. Read the coverage line next to the plan's utilization line.

## 36.6 Lab 36.1: Compare Cost Explorer's recommendation with Formula 36.1

### Prerequisites

- Cost Explorer enabled in the management or member account, with at least 30 days of usage *after* the [Chapter 34](34-right-sizing-accelerated-instances.md) and 35 changes.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch36-commitments/iam-policy-lab-36-1.json`](../ch36-commitments/iam-policy-lab-36-1.json) allows read-only Cost Explorer Savings Plans calls and `savingsplans:Describe*`. It explicitly denies `savingsplans:CreateSavingsPlan`, `ec2:CreateCapacityReservation` and `ec2:PurchaseCapacityBlock`. A purchase is irreversible, so it is a separate, approved step and never part of a lab.

### Execution

```bash
python3 ch36-commitments/commitments.py
python3 ch36-commitments/sp_recommendation.py --type compute --term THREE_YEARS --formula-commit 0.5609
python3 ch36-commitments/sp_recommendation.py --type sagemaker --term ONE_YEAR --formula-commit 0.1548
```

[`sp_recommendation.py`](../ch36-commitments/sp_recommendation.py) calls `GetSavingsPlansPurchaseRecommendation` with a 30-day look-back and prints the recommended hourly commitment next to the formula's. The two answer different questions. Cost Explorer optimizes savings over its look-back for all eligible usage in scope. The formula looks only at the AI compute you modeled. A larger recommendation usually means one of two things: the look-back still contains usage from before right-sizing, or the plan's scope includes other compute.

Status: [`sp_recommendation.py`](../ch36-commitments/sp_recommendation.py) [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
Cost Explorer compute THREE_YEARS: commit $3.1400/h, saves $1,702/month (29.2% of on-demand spend in scope)
Formula 36.1: $0.5609/h; difference $+2.5791/h. A larger recommendation usually means pre-right-sizing usage in the look-back, or other compute in scope.
```

In this simulated run, the Compute recommendation includes the application tier. Use it for the company-wide Compute Savings Plan decision, and use the formula to check that the AI part of it is not oversized.

### Cost exposure

Each Cost Explorer API request costs USD 0.01. The lab makes two.

### Cleanup

Nothing to delete. The lab cannot buy anything.

## 36.7 Verification checklist

- [ ] No commitment was bought for a service until it had been right-sized and had run at its new size for a full look-back period.
- [ ] The committed level for each plan is reached in at least (1 − d) of hours, from hourly usage, not monthly totals.
- [ ] The plan type was chosen with Formula 36.2 under a written "workload leaves the family" scenario.
- [ ] For a Compute Savings Plan, other eligible usage exceeds the commitment in every hour.
- [ ] Query 36.1 runs monthly; utilization below 98 percent or a coverage change above 10 points is investigated.
- [ ] Capacity risk is handled separately from price: ODCRs only where launch failures were observed.
