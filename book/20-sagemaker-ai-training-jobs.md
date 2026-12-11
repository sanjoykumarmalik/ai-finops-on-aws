# Chapter 20. SageMaker AI Training Jobs

> **Field decision.** For each training job, should it run on Spot, with checkpoints, in a warm pool, or plain on-demand, and when is the engineering to make it Spot-safe worth paying for?

## 20.1 What a training job bills

A SageMaker training job bills instance time per second, at the `Train:` usage-type rate for its instance type, multiplied by the instance count. The storage volume and S3 traffic are billed separately. Prices in us-east-1 (AmazonSageMaker offer 20261209015736, 2026-12-10) are [MEASURED]:

| Instance | USD/h | | Instance | USD/h |
|---|---|---|---|---|
| ml.m5.xlarge | 0.23 | | ml.g6.12xlarge | 5.752 |
| ml.c5.2xlarge | 0.408 | | ml.g6e.xlarge | 2.61 |
| ml.g6.xlarge | 1.127 | | ml.p4d.24xlarge | 25.2513 |
| ml.g5.xlarge | 1.408 | | ml.p5.48xlarge | 63.296 |
| ml.g6.2xlarge | 1.222 | | ml.trn1.32xlarge | 24.73 |

Compare ml.g6.12xlarge with the EC2 g6.12xlarge at USD 4.6016 per hour ([Chapter 13](13-cost-categories-and-split-cost-allocation.md)). The managed-training premium is 25 percent. You pay it for job orchestration, Spot management, checkpoint plumbing and per-second billing that ends when the job ends. [Chapter 13](13-cost-categories-and-split-cost-allocation.md)'s always-on EKS node was 34 percent idle, so for batch work the premium is usually cheaper than the idle capacity.

`DescribeTrainingJob` returns everything you need to price a finished job:

- **Formula 20.1:** compute cost = `BillableTimeInSeconds` ÷ 3,600 × `InstanceCount` × hourly price.
- **Formula 20.2:** Spot saving % = (1 − `BillableTimeInSeconds` ÷ `TrainingTimeInSeconds`) × 100.

For Managed Spot Training, SageMaker reports the billable time already reduced by the Spot discount. Formula 20.1 at the on-demand rate therefore gives the Spot cost, and Formula 20.2 is the saving the console shows. The Price List does not publish Spot rates for SageMaker. Your measured Formula 20.2 values are the only Spot price you have. Keep them in Query 20.1's output and use them for planning.

Warm-pool time is billed too. `WarmPoolStatus.ResourceRetainedBillableTimeInSeconds` reports it, and [`job_cost.py`](../ch20-sagemaker-training/job_cost.py) adds it to the job. Some jobs report `BillableTokenCount` instead of instance time, because they are billed by token. The script lists them with no cost rather than pricing them wrongly.

## 20.2 Three levers and their constraints

**Managed Spot Training** runs on spare capacity at a discount. When the capacity is reclaimed, the job is interrupted, and it is resumed when capacity returns. `MaxWaitTimeInSeconds` caps the total wall-clock time, including the wait for capacity. It must be at least `MaxRuntimeInSeconds`.

**Checkpointing** (`CheckpointConfig.S3Uri`) syncs `/opt/ml/checkpoints` to S3, so a resumed job continues from the last checkpoint instead of starting over. Your training code must write checkpoints and load them on start. Most frameworks do both with one setting. The SageMaker built-in XGBoost algorithm used in Lab 20.1 supports checkpoints.

**Managed warm pools** (`ResourceConfig.KeepAlivePeriodInSeconds`, at most 3,600 seconds) keep the instances after a job ends. The next job reuses them if its role, instance type and count, volume, VPC and network settings match exactly. The pool is billed while it waits, and **warm pools cannot be used with Spot instances** (SageMaker Developer Guide, "SageMaker AI Managed Warm Pools").

The constraint forces a choice. A sweep of many short trials can use warm pools on-demand. A long job can use Spot with checkpoints. No job can have both.

## 20.3 The interruption model

[`spot_planner.py`](../ch20-sagemaker-training/spot_planner.py) simulates a job under Spot interruptions:

- **Formula 20.3:** Interruptions arrive at a rate λ per instance per running hour, and any one instance interrupts the whole job. Each interruption costs the work done since the last checkpoint, plus a billed restart overhead r (container start, data download, checkpoint restore).

The defaults are λ = 0.05, r = 6 minutes, a checkpoint every 30 minutes, and a 65 percent Spot discount [ILLUSTRATIVE]. Measure your own discount with Formula 20.2, and your own interruption count from `SecondaryStatusTransitions`.

```bash
python3 ch20-sagemaker-training/spot_planner.py                                   # 3 h, 1 x ml.g6.xlarge
python3 ch20-sagemaker-training/spot_planner.py --hours 48 --instances 8 --price 5.752
```

| Job | On-demand | Spot, no checkpoints | Spot, checkpoints |
|---|---|---|---|
| 3 h × 1 ml.g6.xlarge | USD 3.38 | USD 1.29, always completes | USD 1.23, always completes |
| 48 h × 8 ml.g6.12xlarge | USD 2,209 | USD 3,132, **completes 0% of the time** within 4× wall-clock | USD 909, always completes |

The short job does not need checkpoints. Its chance of finishing three hours without an interruption is high, and a restart costs little. The long multi-node job is the opposite case. Eight instances raise the job's interruption rate to 0.4 per hour, so it almost never runs 48 hours without one. Without checkpoints it restarts from zero every time. It bills more than on-demand and never finishes. **Spot without checkpointing is a gamble that gets worse as jobs get longer and wider.**

## 20.4 Worked example: CompanyASaaSProd's GL-coding retrain

CompanyASaaSProd suggests a general-ledger account for each invoice line. The model is a gradient-boosted classifier, retrained weekly on the latest 13 weeks of reviewer-confirmed codings. Each run takes 20 to 25 minutes on ml.m5.xlarge. A quarterly hyperparameter sweep runs 20 trials of 15 minutes each. The layout model behind the `doc-layout` service ([Chapter 13](13-cost-categories-and-split-cost-allocation.md)) is fine-tuned monthly: 8 hours on ml.g6.12xlarge.

| Job | Per run, on-demand | Per year | Best mode | Per year, best mode |
|---|---|---|---|---|
| GL weekly retrain | USD 0.09 | USD 4.70 | Spot (built-in checkpoints) | about USD 1.60 |
| GL quarterly sweep | USD 7.44 | USD 29.76 | Warm pool, on-demand: USD 6.44 | USD 25.76 |
| Layout monthly fine-tune | USD 46.02 | USD 552 | Spot + checkpoints | about USD 200 |

The figures are [ILLUSTRATIVE] durations at [MEASURED] prices, with a 65 percent Spot discount.

The table makes an uncomfortable point. All of CompanyASaaSProd's training costs under USD 800 a year. Engineering is the expensive input. That gives a rule for when to make a job Spot-safe:

- **Formula 20.5:** make a job Spot-safe only if annual on-demand training spend × Spot discount > engineering cost to add checkpoint and resume, test it, and support it.

At USD 120 an hour, a 16-hour piece of work needs USD 2,954 a year of on-demand training at a 65 percent discount. The GL retrain uses a built-in algorithm whose checkpointing costs nothing to enable, so it goes to Spot. The layout fine-tune saves about USD 350 a year. It goes to Spot only because its training script already checkpoints. Otherwise CompanyASaaSProd would leave it on-demand. The sweep's warm pool saves USD 1 per sweep. CompanyASaaSProd enables it because it removes 19 container setups and shortens the sweep by about 90 minutes, not to save money.

Training is not where CompanyASaaSProd's ML money goes. The GL model is served by the shared inference node, and the layout model by the `doc-layout` pods. That serving cost is the subject of Chapter 34. [Chapter 21](21-large-scale-training-capacity.md) deals with the case where training *is* the bill.

## 20.5 Lab 20.1: Run the GL retrain on Spot and price it from the API

**Status:** All scripts are [TESTED-OFFLINE]: 5 tests, using botocore Stubber for `CreateTrainingJob`, `ListTrainingJobs` and `DescribeTrainingJob`, and DuckDB for Query 20.1. The live job is [UNTESTED].

### Prerequisites

- An S3 bucket in us-east-1 with a `gl-coding/` prefix.
- A training role, `companyasaasprod-sagemaker-training`. Its trust policy is [`training-role-trust.json`](../ch20-sagemaker-training/training-role-trust.json) and its permissions are [`iam-policy-training-role.json`](../ch20-sagemaker-training/iam-policy-training-role.json): S3 under `gl-coding/`, ECR authorization, logs under `/aws/sagemaker/TrainingJobs`, and metrics only in `/aws/sagemaker/*` namespaces.
- A quota for Spot training on ml.m5.xlarge. Check it in Service Quotas, under "ml.m5.xlarge for spot training job usage".

### Least-privilege permissions

[`iam-policy-lab-20-1.json`](../ch20-sagemaker-training/iam-policy-lab-20-1.json) lets the operator create training jobs named `companyasaasprod-gl-*` on ml.m5.xlarge or ml.g6.xlarge only (condition `sagemaker:InstanceTypes`), and only with an `app=companyasaasprod` request tag. It also lets the operator describe and stop those jobs, pass only the training role and only to SageMaker, and write the data prefix.

### Execution

```bash
cd ch20-sagemaker-training
python3 -m pytest -q
python3 make_gl_data.py train.csv validation.csv
aws s3 cp train.csv s3://<bucket>/gl-coding/data/train/train.csv
aws s3 cp validation.csv s3://<bucket>/gl-coding/data/validation/validation.csv
python3 launch_spot_job.py --name companyasaasprod-gl-lab20 --bucket <bucket> --model-version gl-lab20 \
  --role-arn arn:aws:iam::<account>:role/companyasaasprod-sagemaker-training
aws sagemaker describe-training-job --training-job-name companyasaasprod-gl-lab20 \
  --query '{s:TrainingJobStatus,t:TrainingTimeInSeconds,b:BillableTimeInSeconds}'
python3 job_cost.py --name-contains companyasaasprod-gl-lab20
```

### Expected output [SIMULATED OUTPUT]

```
{"job": "companyasaasprod-gl-lab20", "status": "Completed", "instance": "ml.m5.xlarge", "count": 1, "spot": true,
 "training_s": 214, "billable_s": 75, "checkpointed": true, "compute_usd": 0.0048, "warm_pool_usd": 0.0,
 "spot_saving_pct": 64.95, "billable_tokens": null}
total USD 0.00 (instance time only; SageMaker offer 20261209015736)
```

The total prints as USD 0.00 because the job cost half a cent. Query 20.1 ([`sql/20-01-training-cost-by-model-version.sql`](../ch20-sagemaker-training/sql/20-01-training-cost-by-model-version.sql)) shows the same job under `gl-lab20` after the next CUR refresh. A job that appears in [`job_cost.py`](../ch20-sagemaker-training/job_cost.py) but not in Query 20.1 is missing its tag.

### Cost exposure

A few minutes of ml.m5.xlarge at USD 0.23 per hour less the Spot discount, plus a 10 GB volume for the run's duration: under USD 0.05. `MaxRuntimeInSeconds` = 3,600 caps it at USD 0.23 even if something goes wrong.

### Cleanup

```bash
aws s3 rm s3://<bucket>/gl-coding/ --recursive
rm -f train.csv validation.csv
```

Training jobs cannot be deleted. They stop billing when they finish.

## 20.6 Verification checklist

- [ ] Every training job has `MaxRuntimeInSeconds`, and every Spot job has `MaxWaitTimeInSeconds` ≥ `MaxRuntimeInSeconds`.
- [ ] Jobs longer than a few hours, or using more than one instance, checkpoint before they run on Spot.
- [ ] Measured Spot savings (Formula 20.2) are recorded per instance type and used for planning, not a published "up to" figure.
- [ ] Warm pools are used only for sequential on-demand trials, and their retained time appears in job cost.
- [ ] Engineering effort for Spot-safety passed Formula 20.5.
- [ ] Query 20.1 shows no `(untagged)` training spend.
