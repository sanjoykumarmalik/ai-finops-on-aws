# Chapter 19. Amazon Bedrock Model Customization Costs

> **Field decision.** What will a managed fine-tuning program cost over its life, and which controls keep each training run, stored model and deployment accountable?

## 19.1 Four meters, not one

[Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) put CompanyASaaSProd's fine-tuning case on one number: USD 560 per training run. That is the smallest of the four meters a Bedrock customization program runs on. The Price List for us-east-1 (AmazonBedrock offer 20261204184017, 2026-12-10) shows [MEASURED]:

| Meter | Usage type (Nova Lite) | Price | Starts | Stops |
|---|---|---|---|---|
| Training | `USE1-NovaLite-Customization-Training` | USD 0.002 per 1K tokens (Micro 0.001, Pro 0.008, Nova 2 Lite 0.00378) | Job starts | Job ends |
| Storage | `USE1-NovaLite-Customization-Storage` | USD 1.95 per model per month | Model created | **Model deleted** |
| Inference | `USE1-NovaLite-input-tokens-custom-model`, `...-output-tokens-custom-model` | Same as the base model: USD 0.06 / 0.24 per 1M | First call | Deployment deleted |
| RFT (Nova 2 Lite) | `USE1-Nova2.0Lite-RFT-Training-Hours` | USD 80 per training hour | Job starts | Job ends |

Training is billed per token processed, so its formula is:

**Formula 19.1:** training cost = records × average tokens per record × epochs × price per 1K tokens ÷ 1,000

The fourth meter is the one teams forget. Reinforcement fine-tuning is billed by the hour, so its cost depends on how long the reward loop runs, not on the dataset size. A 40-hour RFT run costs USD 3,200, almost six times CompanyASaaSProd's supervised run.

On-demand inference for custom Nova models needs no provisioned capacity. You call `CreateCustomModelDeployment` and use the deployment ARN as the `modelId` (Amazon Bedrock User Guide, "Deploy a custom model for on-demand inference"). It is available in US East (N. Virginia) for Nova Lite, Nova 2 Lite, Nova Micro and Nova Pro, for models customized on or after 16 July 2025. Because custom-model tokens are billed at the base model's rate, the per-call economics of [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) hold. They hold, that is, only if you deploy on demand. Provisioned Throughput for a custom model is a different cost structure. It is covered in Chapter 24.

## 19.2 Worked example: CompanyASaaSProd's 24-month lifecycle

```bash
python3 ch19-bedrock-customization/bedrock_customization_cost.py
```

```
AmazonBedrock offer 20261204184017, us-east-1. 20,000 records x 7,000 tokens x 2 epochs; 24 months, retrain every 6.
model         train $/run  runs  storage $   eval $     $/call  inference $  custom %
nova-micro            280     4      93.60    3,600   0.000161        4,637     50.9%
nova-lite             560     4      93.60    3,600   0.000276        7,949     42.7%
nova-pro            2,240     4      93.60    3,600   0.003680      105,984     10.7%
nova-2-lite         1,058     4      93.60    3,600   0.002290       65,952     10.7%
Nova 2 Lite RFT, 10 training hours: $800 per run
Nova 2 Lite RFT, 40 training hours: $3,200 per run
```

The assumptions are [ILLUSTRATIVE]: 1.2 million calls a month at 1,800 input and 700 output tokens, two model versions kept at all times (the live one and the rollback), and USD 900 of evaluation per run. [Chapter 22](22-cost-of-experimentation-and-evaluation.md) derives that figure: about 157,000 paired invoices are needed to tell Nova Lite from Haiku at the 0.1-point margin [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) found. The table does not include the engineering hours that [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) counted.

Three conclusions follow.

- **For a small model, customization is a large share of lifetime cost, and evaluation is most of it.** For Nova Lite, training, storage and evaluation are 43 percent of the 24-month spend. Evaluation alone is USD 3,600, against USD 2,240 of training. For Nova Pro the share is 11 percent, because its inference costs so much more. On a small model, the retrain cadence matters as much as the token price.
- **Nova 2 Lite costs 8 times as much per call as Nova Lite.** Its custom-model rates are USD 0.30 per million input and USD 2.50 per million output. Choose it only if the evaluation shows a quality gain worth USD 0.002 per call. Each first-pass failure costs about USD 1.51 in retries and reviews ([Chapter 18](18-prompt-retrieve-fine-tune-or-train.md)), so that means a first-pass gain of at least 0.13 points.
- **Storage is small but never stops.** USD 93.60 over 24 months is noise. Twenty abandoned experiment models, kept for two years, cost USD 936 and own nothing. Query 19.1 finds them.

## 19.3 Data is the expensive input

At CompanyASaaSProd the training data already exists: reviewers correct about 27,000 invoices a month, and every correction is a labelled example. That is the main reason the fine-tuning case works at all. If someone had to label the data from scratch, 20,000 examples at 4 minutes each would cost USD 60,000 at the [Chapter 3](03-ai-unit-economics.md) rate. That is 107 times the training run.

[`prepare_dataset.py`](../ch19-bedrock-customization/prepare_dataset.py) turns corrections into a dataset and enforces the rules that protect both cost and quality:

1. **Drop records whose corrected JSON does not parse.** Training on them teaches the model to emit broken JSON, which fails validation and is retried.
2. **Drop exact duplicates** (the [Chapter 17](17-data-quality-as-a-cost-lever.md) hash), keeping the latest review.
3. **Cap any one tenant** at 40 percent of the examples, so CompanyB's formats do not crowd out the long tail.
4. **Hold out a validation set** split by a hash of the invoice ID, so reruns give the same split and runs can be compared.
5. **Enforce the service limits before upload.** Nova understanding models accept 8 to 20,000 samples with up to 32k tokens of context (Amazon Nova User Guide, "Preparing data for fine-tuning"). A job rejected for limits wastes no money, but a dataset silently truncated to fit them wastes the run.

Records use the `bedrock-conversation-2024` schema: an optional system prompt, then a user turn and an assistant turn, where the first turn must be the user's and the last the assistant's.

## 19.4 Controls that keep runs accountable

[`customization_job.py`](../ch19-bedrock-customization/customization_job.py) wraps the four API calls. It adds three controls that a console click does not have.

**A cost cap checked before submission.** `start` refuses to submit when the Formula 19.1 estimate exceeds `--max-usd` (default USD 1,000). Bedrock has no per-job budget. The cap is the cheapest guardrail you can have, and it catches the common mistake of a dataset path that points to a whole year instead of a month. [Chapter 47](47-anomaly-detection.md)'s AI cost budgets provide the account-level limit.

**Tags on the job and on the model.** `jobTags` and `customModelTags` both carry `app`, `feature`, `model_version` and `cost_center`. The deployment carries the same tags. After you activate `model_version` as a cost-allocation tag ([Chapter 9](09-tagging-strategy.md)), Query 19.1 shows training, storage and inference for each version on one line. Rows that have no tag are reported as `(untagged)` and are not dropped.

**Retirement as a command.** `retire` deletes the deployment and then the model. Storage stops only at deletion. CompanyASaaSProd's runbook keeps two versions. When version *n*+1 has served production for 30 days, version *n*−1 is retired.

## 19.5 Lab 19.1: Prepare a dataset, start a capped and tagged fine-tuning job, and retire it

**Status:** All scripts are [TESTED-OFFLINE]: 5 tests, using botocore Stubber for `CreateModelCustomizationJob`, `CreateCustomModelDeployment`, `DeleteCustomModelDeployment` and `DeleteCustomModel`, and DuckDB for the SQL. The live job is [UNTESTED].

### Prerequisites

- An S3 bucket in us-east-1 with `customization/data/` and `customization/output/` prefixes.
- A service role, `companyasaasprod-bedrock-customization`. Its trust policy is [`customization-role-trust.json`](../ch19-bedrock-customization/customization-role-trust.json), which pins `aws:SourceAccount` and the customization-job ARN pattern. Its permissions are in [`iam-policy-customization-role.json`](../ch19-bedrock-customization/iam-policy-customization-role.json).
- Confirm the customizable base-model identifier: `aws bedrock list-foundation-models --by-customization-type FINE_TUNING --query "modelSummaries[?contains(modelId,'nova-lite')].modelId"`. The scripts use `amazon.nova-lite-v1:0:300k`.

### Least-privilege permissions

[`iam-policy-lab-19-1.json`](../ch19-bedrock-customization/iam-policy-lab-19-1.json) grants:

- `CreateModelCustomizationJob` and `TagResource` on job, custom-model and base-model ARNs.
- Read and stop actions on jobs.
- Deploy, invoke and delete on custom models and deployments.
- `iam:PassRole` for the one role, only to `bedrock.amazonaws.com`.
- S3 write access to the `customization/` prefix.

### Execution

```bash
cd ch19-bedrock-customization
python3 -m pytest -q
python3 bedrock_customization_cost.py
python3 sample_corrections.py 1200 > corrections.jsonl          # or export your own reviewer corrections
python3 prepare_dataset.py corrections.jsonl --out ./ds
aws s3 cp ./ds/ s3://<bucket>/customization/data/v1/ --recursive
python3 customization_job.py start --name lab19-v1 \
  --role-arn arn:aws:iam::<account>:role/companyasaasprod-bedrock-customization \
  --train-uri s3://<bucket>/customization/data/v1/train.jsonl \
  --val-uri s3://<bucket>/customization/data/v1/validation.jsonl \
  --out-uri s3://<bucket>/customization/output/ --model-version lab19-v1 --est-usd 16 --max-usd 25
python3 customization_job.py status <jobArn>
python3 customization_job.py deploy <outputModelArn> --model-version lab19-v1     # optional
```

### Expected output

The output of [`prepare_dataset.py`](../ch19-bedrock-customization/prepare_dataset.py) is [MEASURED] by running it offline on the synthetic corrections:

```
{"train": 906, "validation": 113, "train_tokens": 3993961, "dropped": {"duplicate": 27, "bad_json": 12,
 "tenant_cap": 142}, "per_tenant": {...}, "avg_tokens": 4408, "est_training_usd": 15.98}
```

The live calls are [SIMULATED OUTPUT]:

```
arn:aws:bedrock:us-east-1:222233334444:model-customization-job/amazon.nova-lite-v1:0:300k/abc123example
{"status": "InProgress", "outputModelArn": null, ...}
{"status": "Completed", "outputModelArn": "arn:aws:bedrock:us-east-1:222233334444:custom-model/...", ...}
```

### Cost exposure

- Training: about 4.0 million tokens × 2 epochs at USD 0.002 per 1K, which is USD 16.
- Storage: USD 1.95 per month, charged until you delete the model.
- Inference: base Nova Lite rates, a fraction of a cent for a few test calls.

Set `--max-usd` before you start.

### Cleanup

```bash
python3 customization_job.py retire <deploymentArn> <customModelArn>   # or: aws bedrock delete-custom-model --model-identifier <arn>
aws s3 rm s3://<bucket>/customization/ --recursive
```

Query 19.1 ([`sql/19-01-custom-model-lifecycle-cost.sql`](../ch19-bedrock-customization/sql/19-01-custom-model-lifecycle-cost.sql)) shows the training, storage and inference lines under the `lab19-v1` tag once the CUR refreshes. Run it again the following month, after cleanup. The storage line should be gone.

## 19.6 Verification checklist

- [ ] Every training run has a Formula 19.1 estimate and a cap checked before submission.
- [ ] Jobs, custom models and deployments carry `model_version` and `feature` tags, and Query 19.1 shows no `(untagged)` rows.
- [ ] The number of stored model versions matches the retention rule (two at CompanyASaaSProd). Older versions are deleted, not just undeployed.
- [ ] RFT runs have an hour cap and a separate estimate. They are not priced as supervised runs.
- [ ] The dataset passed the parse, duplicate, tenant-cap and limit checks, and the validation split is stable across reruns.
- [ ] Custom models are deployed on demand unless [Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md)'s Provisioned Throughput analysis says otherwise.
