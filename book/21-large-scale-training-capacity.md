# Chapter 21. Large-Scale Training Capacity

> **Field decision.** For a multi-node training run, should you buy reserved capacity (an EC2 Capacity Block or a SageMaker training plan), run a HyperPod cluster, or take on-demand, and how long should the reservation be?

## 21.1 When capacity becomes the bill

[Chapter 20](20-sagemaker-ai-training-jobs.md)'s jobs cost dollars. Their risk was engineering time. A run on eight p5.48xlarge instances is different. At USD 55.04 per instance-hour on EC2 on-demand (AmazonEC2 offer 20261209231659, us-east-1, Linux, shared tenancy) [MEASURED], it costs USD 440 an hour. Two decisions now matter more than the instance type. The first is whether you can get the capacity at all. The second is how many reserved hours you leave unused.

AWS offers four ways to get capacity for such a run. Prices are [MEASURED] where the Price List publishes them:

| Path | Price per p5.48xlarge hour | Payment | What you get |
|---|---|---|---|
| EC2 on-demand | USD 55.04 | Per second while running | No assurance that 8 instances are free at once |
| EC2 Capacity Block for ML | Set by supply and demand at purchase; not in the Price List | **Up front, no cancellation** | Assured instances, co-located in an UltraCluster, for 1 to 14 days or multiples of 7 days up to 182 days, starting up to 8 weeks ahead |
| SageMaker training plan | Upfront fee from `SearchTrainingPlanOfferings` | Up front, no cancellation | Reserved capacity for training jobs, HyperPod clusters or endpoints (one target type per plan) |
| SageMaker HyperPod cluster | USD 66.048 (`USE1-Cluster:ml.p5.48xlarge`) | Per hour while the cluster exists | Managed cluster with node health checks, automatic node replacement and job auto-resume |

For comparison, SageMaker training jobs bill ml.p5.48xlarge at USD 63.296. The managed premium over EC2 is 15 percent for training jobs and 20 percent for HyperPod.

Two Capacity Block rules shape the arithmetic (Amazon EC2 User Guide, "Capacity Blocks for ML"):

- A block ends at 11:30 UTC, and its instances start terminating 30 minutes before the end. The last half hour is not usable.
- The upfront price is charged whether or not you use the block. The bill shows used and unused reservation time as separate lines, and only a premium operating system adds a usage charge. Savings Plans and Reserved Instance discounts do not apply.

## 21.2 How long will the run take?

The cost of a reservation depends on how long the run really takes, so start there:

- **Formula 21.0:** training FLOPs ≈ 6 × parameters × tokens. Node-hours = FLOPs ÷ (GPUs per node × peak FLOP/s × MFU) ÷ 3,600.

CompanyASaaSProd's ML team proposes continued pre-training of an 8-billion-parameter open-weight model on 200 billion tokens of AP documents. The model would serve as a base for the [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) "train" option. At 989 dense BF16 TFLOP/s per H100 and 40 percent MFU [ILLUSTRATIVE], that is 843 node-hours: about 105 hours on 8 nodes.

That figure is a median, not a promise. [`capacity_risk.py`](../ch21-training-capacity/capacity_risk.py) treats the throughput as uncertain (lognormal, σ = 0.20) and adds node failures. The rate is 0.02 per node-day. Each failure costs 1.5 hours on self-managed EC2 (detect, replace, reload the checkpoint), or 0.3 hours on HyperPod with auto-resume [ILLUSTRATIVE]:

- **Formula 21.1:** H = (N ÷ k) × X + failures × restart time, where X ~ lognormal(0, σ).

The simulated run takes a median of 106 hours and a p90 of 138 hours. The 32-hour spread between them is the risk you are buying a reservation against.

## 21.3 Worked example: how many days to reserve

```bash
python3 ch21-training-capacity/capacity_risk.py
```

```
8B continued pre-training, 200B tokens: 841 node-hours on 8 x p5.48xlarge (Formula 21.0 gives 843)
EC2 20261209231659 on-demand $55.04/h; HyperPod $66.048/h; block $33.02/h [ILLUSTRATIVE]; overflow $75.04/h
Wall-clock hours (EC2): median 106, p90 138; critical ratio 0.56 -> B* 110 h

option                                    fixed $  expected $  P(overflow)  utilization
EC2 on-demand (if 8 x p5 can be had)            0      47,751            -        100%
HyperPod cluster, on-demand                     0      56,842            -        100%
Capacity Block 4 d                         25,362      35,111          70%         96%
Capacity Block 5 d                         31,703      34,489          28%         87%
Capacity Block 6 d                         38,044      38,612           7%         75%
Capacity Block 7 d                         44,384      44,472           1%         64%
Capacity Block 8 d                         50,725      50,738           0%         56%
```

The block rate is [ILLUSTRATIVE]: 60 percent of on-demand. Replace it with the effective rate of a real offering (Lab 21.1). Hours that run past the block are priced at on-demand plus a USD 20 per node-hour delay penalty. The penalty stands for the team waiting and for the risk that 8 instances cannot be found [ILLUSTRATIVE].

- **Formula 21.2:** expected cost(D) = block fee(D) + E[hours past the block] × k × overflow rate.

This is a newsvendor problem. An unused reserved hour costs the block rate. A missing hour costs the overflow rate. Ignoring whole-day granularity, the cheapest block length B\* satisfies:

- **Formula 21.3:** P(H ≤ B\*) = (overflow rate − block rate) ÷ overflow rate.

Here the ratio is 0.56, so B\* is 110 hours. That is just above the median, far below the p90.

Three lessons follow.

1. **Reserve near the median, not the worst case.** The "safe" 7-day block costs USD 44,384. That is 29 percent more than the 5-day block's expected USD 34,489, and within 7 percent of on-demand. Most of a reservation's discount is lost on hours you never use. The 5-day block overflows 28 percent of the time, and the expected cost of those overflows is built into its USD 34,489.
2. **A reservation is not a discount by itself.** Run `--block-rate-ratio 0.95` and every block loses to on-demand. The case for a block is assured capacity at a rate well below on-demand. Fetch the real offering before you argue the case.
3. **HyperPod's premium buys resilience, not price.** HyperPod costs 19 percent more than EC2 on-demand, and in this model it never wins on expected cost. It wins when the failure rate is high, when runs last weeks, or when the team would otherwise build node replacement and auto-resume itself. That is an engineering cost ([Chapter 20](20-sagemaker-ai-training-jobs.md), Formula 20.5). A training plan targeted at a HyperPod cluster combines the two benefits, assured capacity and resilience. Price it from `SearchTrainingPlanOfferings` with `TargetResources=["hyperpod-cluster"]`.

Overflow has a second cost the model includes only as the penalty. If the block ends with the job unfinished, the instances terminate at 11:00 UTC. A job that has not checkpointed in the last half hour loses that work too. Write a checkpoint on the EventBridge warning, which arrives 10 minutes before termination begins.

## 21.4 Who owns the risk

Utilization risk belongs to the team that chose the block length. CompanyASaaSProd applies three rules:

- The upfront fee is booked to the training run's `model_version` in the month of purchase ([Chapter 23](23-measuring-training-roi.md)). It is not booked to the platform.
- Unused block hours are reported on the run's cost line. The CUR shows used and unused reservation time as separate lines, and the reservation ARN links the upfront fee to its usage. [Chapter 7](07-cur2-data-exports-athena.md)'s queries extend to these lines.
- A block over USD 25,000 needs the Formula 21.2 table, with a real offering price, in the approval request ([Chapter 48](48-budgets-and-guardrails-on-spend.md)).

## 21.5 Lab 21.1: Price real offerings without buying them

**Status:** All scripts are [TESTED-OFFLINE]: 5 tests, using botocore Stubber for `DescribeCapacityBlockOfferings`, `SearchTrainingPlanOfferings` and a dry-run `PurchaseCapacityBlock`. Live calls are [UNTESTED].

### Prerequisites

- An AWS account in us-east-1. No running resources are needed, and the lab buys nothing.

### Least-privilege permissions

[`iam-policy-lab-21-1.json`](../ch21-training-capacity/iam-policy-lab-21-1.json) allows only the read calls: `DescribeCapacityBlockOfferings`, `DescribeCapacityReservations`, `SearchTrainingPlanOfferings`, `ListTrainingPlans` and `DescribeTrainingPlan`. It explicitly **denies** `PurchaseCapacityBlock`, `PurchaseCapacityBlockExtension` and `CreateTrainingPlan`. Purchases are made from a separate role, after approval.

### Execution

```bash
cd ch21-training-capacity
python3 -m pytest -q
python3 capacity_risk.py
python3 find_offerings.py --instance-type p5.48xlarge --count 8 --days 5
python3 capacity_risk.py --block-rate-ratio <effective_rate / 55.04>
python3 find_offerings.py --dry-run-purchase <CapacityBlockOfferingId>      # proves the deny works
```

### Expected output [SIMULATED OUTPUT]

```
{"source": "ec2-capacity-block", "id": "cb-0123456789abcdef0", "az": "us-east-1a", "start": "2026-12-21 11:30:00+00:00",
 "end": "2026-12-26 11:30:00+00:00", "hours": 120, "count": 8, "upfront_usd": 31699.2, "effective_rate": 33.02}
{"source": "sagemaker-plan:training-job", "id": "tpo-...", "hours": 120.0, "count": 8, "upfront_usd": 38016.0,
 "effective_rate": 39.6}
denied: UnauthorizedOperation
```

The search may return no offerings. That is a result too: it shows the capacity cannot be had on those dates at any price. Widen the date range or the instance types, or plan the run as smaller pieces.

### Cost exposure

USD 0. Describe and search calls are free, and the dry run buys nothing.

### Cleanup

None.

## 21.6 Verification checklist

- [ ] Run length is estimated with Formula 21.0 and an explicit uncertainty, not a single number.
- [ ] Block length was chosen with Formula 21.2 using a real offering's effective rate, and the overflow plan is written down.
- [ ] Jobs checkpoint often enough that a block ending mid-run loses less than an hour.
- [ ] Upfront fees and unused reservation hours are booked to the training run, not the platform.
- [ ] Purchase permissions are held only by a role used after approval. Read-only roles explicitly deny purchases.
