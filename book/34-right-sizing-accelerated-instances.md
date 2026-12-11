# Chapter 34. Right-Sizing Accelerated Instances

> **Field decision.** Which instance gives the lowest CPSO at our latency SLO?

## 34.1 What right-sizing means for an accelerator

Right-sizing a CPU fleet usually means "the average CPU is 12 percent, so halve the instance." For accelerated instances that rule is wrong in both directions:

- A GPU instance bundles four resources: accelerators, accelerator memory, host vCPUs and host memory. The binding one is often not the GPU. A document-layout service renders pages on the CPU before the GPU sees them.
- The cheapest accelerator per hour is not the cheapest per unit of work at the SLO, and some models do not run on some accelerators at all without engineering work.
- Availability sets a floor. Two small instances in two Availability Zones may cost more than the one big instance they replace and still be the right answer.

So right-sizing is a constrained minimization. Among layouts that meet the SLO at the weekday peak, with one instance lost, on accelerators that run the model, pick the one with the lowest cost per successful outcome. Price per hour is an input, not the answer.

## 34.2 Starting point: CompanyASaaSProd's node after Chapter 33

[Chapter 33](33-measuring-gpu-utilization.md) left CompanyASaaSProd with three findings about its g6.12xlarge EKS node (4 × NVIDIA L4, 48 vCPU, 192 GiB, USD 4.6016 an hour, USD 3,359 a month):

- **doc-layout** (2 GPUs) is idle: 5.4 percent GPU busy on average.
- **reranker** (1 GPU) is idle: 0.3 percent busy.
- **eval-batch** (1 GPU, 6 hours a day) is busy but inefficient. After moving to bf16 and batches of 32, it needs 1.8 hours a day.

[Chapter 13](13-cost-categories-and-split-cost-allocation.md) promised that the eval job would move to its own g6.xlarge that runs only while the job runs. [Chapter 31](31-sagemaker-ai-inference-options.md) moved the GL classifier off GPUs entirely, so it is not part of this chapter.

## 34.3 Worked example: seven layouts against four constraints

[`right_size.py`](../ch34-right-sizing/right_size.py) tests each layout for the two serving pods against four constraints at the weekday peak (3.3 times the mean hour), assuming one instance is lost and the survivors carry the whole peak:

1. **Accelerator:** capacity at the SLO used ≤ 70 percent ([Chapter 33](33-measuring-gpu-utilization.md)'s band). Per-unit capacity comes from [Chapter 33](33-measuring-gpu-utilization.md)'s best configuration on an L4: doc-layout 43.6 pages a second per GPU (bf16, batch 32); reranker 24 questions a second (batch 3). Other accelerators are scaled by speed factors: A10G 1.1, L40S 2.0, Inferentia2 1.2 [ILLUSTRATIVE; replace with your load test].
2. **Host:** vCPU at peak ≤ 70 percent, and memory fits. doc-layout needs 0.5 vCPU-seconds per page and 12 GiB resident; the reranker 0.6 vCPU-seconds per question and 8 GiB; the system needs 3 GiB [ILLUSTRATIVE].
3. **Accelerator support:** doc-layout is not compiled for AWS Neuron, so it cannot run on Inferentia2 without a porting project.
4. **Availability:** at least two instances for each serving pod.

Instance prices and shapes come from the Price List rows in the `batch5` snapshot (EC2 offer 20261209231659) [MEASURED]. Lab 34.1 checks the shapes against `DescribeInstanceTypes`.

| Instance | vCPU | GiB | Accelerator | USD per hour |
|---|---|---|---|---|
| g6.xlarge | 4 | 16 | 1 × L4 | 0.8048 |
| g6.2xlarge | 8 | 32 | 1 × L4 | 0.9776 |
| g5.xlarge | 4 | 16 | 1 × A10G | 1.006 |
| g6e.xlarge | 4 | 32 | 1 × L40S | 1.861 |
| inf2.xlarge | 4 | 16 | 1 × Inferentia2 | 0.7582 |
| g6.12xlarge | 48 | 192 | 4 × L4 | 4.6016 |

```bash
python3 ch34-right-sizing/right_size.py
```

```
Serving layouts for doc-layout + reranker, EC2 us-east-1 2026-12-10, peak with one instance lost.

  today: 1 x g6.12xlarge (all pods)                         $   3,359/month  ok
  A 2 x g6.xlarge shared                                    $   1,175/month  FAIL g6.xlarge: needs 23 GiB of 16
  B 2 x g6.2xlarge shared                                   $   1,427/month  ok
  C 2 x g5.xlarge shared                                    $   1,469/month  FAIL g5.xlarge: needs 23 GiB of 16
  D 2 x g6e.xlarge shared                                   $   2,717/month  ok
  E 2 x inf2.xlarge shared                                  $   1,107/month  FAIL doc-layout does not run on Inferentia2
  F split: 2 x g6.xlarge layout + 2 x inf2.xlarge reranker  $   2,282/month  ok

  eval-batch on its own g6.xlarge, bf16 batch 32: 1.8 h/day, $44/month
  chosen: B 2 x g6.2xlarge shared + eval-batch = $1,471/month against $3,359 today; saves $1,888/month
```

What the table teaches:

- **The GPU was never the constraint.** With one instance lost, the surviving L4 runs at 9.6 percent of its SLO capacity at peak. Every layout passes the accelerator test with room to spare.
- **Host memory was.** The two pods need 23 GiB together. The 16 GiB instances (A, C) fail, even though A is the cheapest GPU layout per hour. g6.2xlarge has the same L4 as g6.xlarge with twice the vCPUs and memory, for USD 0.17 an hour more.
- **The cheapest accelerator fails on support.** Two inf2.xlarge instances (E) would be the cheapest layout of all, but only if doc-layout were ported to Neuron. The reranker alone runs there, which gives the split layout F. Splitting costs USD 855 a month more than sharing B, because two small services each pay for their own pair of instances.
- **The fastest accelerator is the wrong one.** g6e.xlarge (L40S) has twice the throughput of an L4 and passes every test, but nothing here needs that throughput. It costs 1.9 times as much as B.

### From instance cost to CPSO

The change saves USD 1,888 a month (USD 22,656 a year), or USD 0.0016 per invoice. [Chapter 25](25-model-selection-and-routing.md) left the extraction CPSO at USD 0.0903 after routing, so this is under 2 percent of it. It is still worth doing, for two reasons. It is permanent, and it must happen *before* [Chapter 36](36-commitments-for-ai-compute.md) commits to any compute. Committing to the g6.12xlarge would have locked in USD 1,888 a month of waste for one or three years.

The latency SLO is unchanged. doc-layout's batch of 32 takes 734 ms on an L4, under the 1,500 ms SLO with one batch queued. The reranker's batch of 3 takes 125 ms, under 300 ms.

## 34.4 The decision

CompanyASaaSProd moves doc-layout and the reranker to an EKS node group of 2 × g6.2xlarge in two Availability Zones (layout B). Each node runs one copy of each pod, with GPU time-slicing so both pods share the L4.

Eval-batch moves to its own Karpenter node pool of g6.xlarge with a scale-to-zero consolidation policy. A node is launched when the job's pod is scheduled and removed when it finishes. The job runs bf16 with batches of 32, for 1.8 hours a day.

The decision rule for future right-sizing:

1. Start from [Chapter 33](33-measuring-gpu-utilization.md)'s cost per unit and floor, not from average GPU busy.
2. List every resource the service binds: accelerator, accelerator memory, vCPU, host memory, network, local disk.
3. Test each candidate at the weekday peak with one instance lost, on accelerators that run the model today. A port to another accelerator is a project with its own business case, not a right-sizing.
4. Choose the cheapest passing layout. Prefer sharing a node between small services over a pair of nodes per service.
5. Right-size before you commit ([Chapter 36](36-commitments-for-ai-compute.md)).

## 34.5 Prove that the change landed

Query 34.1 lists accelerated EC2 instance-hours and cost by instance type and `feature` tag. Run it for the month before and the month after the change. The g6.12xlarge line should disappear, and two g6.2xlarge lines of about 1,460 hours and USD 1,427 should take its place, plus about 55 hours of g6.xlarge for eval.

```sql
-- excerpt; full query in ch34-right-sizing/sql/34-01-accelerated-instance-hours.sql
SELECT regexp_extract(line_item_usage_type, ':(.*)$', 1)                  AS instance_type,
       COALESCE(element_at(tags, 'resourceTags/user:feature'), 'untagged') AS feature,
       COUNT(DISTINCT line_item_resource_id)                               AS instances,
       ROUND(SUM(line_item_usage_amount), 1)                               AS instance_hours,
       ROUND(SUM(line_item_unblended_cost), 2)                             AS cost_usd
FROM ${cur_table}
WHERE billing_period = '${period}' AND line_item_product_code = 'AmazonEC2'
  AND line_item_usage_type LIKE '%BoxUsage:%'
GROUP BY 1, 2 ORDER BY cost_usd DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with the [Chapter 13](13-cost-categories-and-split-cost-allocation.md) simulated data plus inserted rows; [UNTESTED] on Athena.

The query includes `SavingsPlanCoveredUsage` and `DiscountedUsage` lines so that it still counts hours after [Chapter 36](36-commitments-for-ai-compute.md) adds commitments. Once that happens, read `instance_hours`, not `cost_usd`, to compare months.

## 34.6 Lab 34.1: Check instance shapes before you trust a plan

### Prerequisites

- Python 3.11+ and boto3, with credentials for any account in us-east-1.

### Least-privilege permissions

[`ch34-right-sizing/iam-policy-lab-34-1.json`](../ch34-right-sizing/iam-policy-lab-34-1.json) allows `ec2:DescribeInstanceTypes` (which does not support resource-level permissions) and Athena query actions on the `finops` workgroup only.

### Execution

```bash
cd ch34-right-sizing
python3 instance_shapes.py
python3 right_size.py
```

[`instance_shapes.py`](../ch34-right-sizing/instance_shapes.py) reads vCPU, memory and accelerators (GPUs or Neuron devices) for every instance type in `right_size.SHAPES`, and prints any difference from the values the plan uses.

Status: [`instance_shapes.py`](../ch34-right-sizing/instance_shapes.py) [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS. The offline test also checks `SHAPES` against the Price List attributes in the snapshot.

### Expected output [SIMULATED OUTPUT]

```
g5.xlarge     vCPU   4  GiB   16  accelerators 1 A10G
g6.12xlarge   vCPU  48  GiB  192  accelerators 4 L4
g6.2xlarge    vCPU   8  GiB   32  accelerators 1 L4
g6.xlarge     vCPU   4  GiB   16  accelerators 1 L4
g6e.xlarge    vCPU   4  GiB   32  accelerators 1 L40S
inf2.xlarge   vCPU   4  GiB   16  accelerators 1 Inferentia2
differences from right_size.SHAPES: none
```

### Cost exposure

`DescribeInstanceTypes` is free. The load test that produces your own speed factors is not: an hour on each of five candidate instances costs about USD 5.40 On-Demand in us-east-1.

### Cleanup

Nothing to delete. Terminate any load-test instances you launched.

## 34.7 Verification checklist

- [ ] Every accelerated service has a load-tested capacity at its SLO on each candidate instance, with the configuration that produced it.
- [ ] The right-sizing test checks host vCPU and memory, not only the accelerator.
- [ ] Every serving layout survives the loss of one instance at the weekday peak.
- [ ] Batch and evaluation jobs run on nodes that exist only while the job runs.
- [ ] Query 34.1 confirms the change in instance-hours in the following month.
- [ ] No commitment is bought for an instance family before its services are right-sized.
