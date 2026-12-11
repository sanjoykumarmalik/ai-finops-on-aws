# Chapter 31. SageMaker AI Inference Options

> **Field decision.** Which hosting option matches our traffic pattern?

## 31.1 Four ways to pay for the same model

Part V priced models that AWS hosts and bills per token. Part VI prices models that CompanyASaaSProd hosts itself. On Amazon SageMaker AI, the same model container can be served in four ways, and each one bills differently [MEASURED: Price List AmazonSageMaker offer 20261209015736, us-east-1, 2026-12-10]:

| Option | Billed for | Example price | What you give up |
|---|---|---|---|
| **Real-time endpoint** | Instance-hours while the endpoint exists | ml.c7i.xlarge USD 0.214/h; ml.g6.xlarge USD 1.1267/h | Nothing; you pay for idle capacity |
| **Asynchronous inference** | Instance-hours while instances run | Same hourly rates (`AsyncInf` usage types) | Responses go to S3; requests queue; payloads up to 1 GB and processing up to one hour |
| **Serverless inference** | Compute seconds by memory size, plus data processed | 2 GB: USD 0.00004 per second | No GPUs, no multi-model endpoints, no VPC configuration, cold starts |
| **Batch transform** | Instance-hours of the job | Same hourly rates (`Tsform` usage types) | No per-request latency at all |

Data processed in and out of an endpoint costs USD 0.016 per GB each way (`Hst:Data-Bytes-In`, `Hst:Data-Bytes-Out`).

Serverless also offers *provisioned concurrency*. It keeps a number of workers warm for a flat per-second fee (2 GB: USD 0.0000233 per second) and lowers the usage rate (2 GB: USD 0.00001 per second).

The four options are four answers to one question: how much idle capacity are you willing to pay for, in exchange for which latency? The traffic shape answers it, not the model.

## 31.2 The model CompanyASaaSProd is overpaying for

CompanyASaaSProd's general-ledger (GL) classifier suggests an account for each invoice line ([Chapter 20](20-sagemaker-ai-training-jobs.md)). It is a gradient-boosted classifier, retrained weekly. One request per invoice carries about four lines. Today it runs where [Chapter 4](04-the-running-workload-companyasaasprod.md) put it: a real-time endpoint on two ml.g6.xlarge GPU instances, which costs USD 1,645 a month. [Chapter 13](13-cost-categories-and-split-cost-allocation.md)'s synthetic bill shows those 48 instance-hours a day.

Two things are wrong with that, and only one of them is about the hosting option:

- **A gradient-boosted model does not use a GPU.** On ml.c7i.xlarge it answers in about 12 ms, against 14 ms on ml.g6.xlarge [ILLUSTRATIVE, from [Chapter 34](34-right-sizing-accelerated-instances.md)'s load-test method]. The GPU instance costs 5.3 times as much for the same latency.
- **The traffic is tiny.** 1.2 million requests a month is 0.46 requests a second on average and 1.5 at the weekday peak. One CPU core could serve the peak with 98 percent of its time idle.

## 31.3 Worked example: four options for the GL classifier

[`inference_options.py`](../ch31-sagemaker-inference/inference_options.py) prices each option from the `batch5` price snapshot ([`common/pricing/batch5-us-east-1-2026-12-10.json`](../common/pricing/batch5-us-east-1-2026-12-10.json)), using:

- the service profile in [`common/companyasaasprod_ml.py`](../common/companyasaasprod_ml.py);
- the 730-hour traffic shape from Chapter 24.

```bash
python3 ch31-sagemaker-inference/inference_options.py
```

```
GL classifier (1.2M requests/month, CPU model, SLO 2 s):
  real-time 2 x ml.g6.xlarge (today)            $ 1,645.11/month
  real-time 2 x ml.c7i.xlarge                   $   312.57/month
  asynchronous 1 x ml.c7i.xlarge                $   156.35/month
  serverless 2 GB                               $     2.05/month
  serverless 2 GB + 1 provisioned concurrency   $    61.84/month
  serverless peak concurrency 0.06; serverless stays cheaper than 2 x ml.c7i.xlarge below 195M requests/month (Formula 31.1)
  batch transform re-score of 13 weeks (3.6M invoices) on 1 x ml.c7i.xlarge: $0.66, 3.1 h
```

Prices are [MEASURED]. Latencies, volumes, the 6-minute startup and the 15-minute scale-in cooldown are [ILLUSTRATIVE].

How each line is computed:

- **Real-time** keeps two instances for availability across two Availability Zones. At CompanyASaaSProd's peak, two is also more than enough. Moving from GPU to CPU instances saves USD 1,333 a month and changes nothing else.
- **Asynchronous** can scale to zero, but only when no requests arrive for longer than the scale-in cooldown. CompanyASaaSProd's quietest hour still brings about 156 invoices, so the instance never scales in. Async still saves half of the real-time cost, because one instance is enough: requests wait in the queue while an instance is replaced, instead of failing.
- **Serverless** bills only compute seconds: 1.2 million × 0.040 s × USD 0.00004 = USD 1.92, plus USD 0.13 of data processed. Its peak concurrency is 0.06, far under the 200-per-endpoint maximum.

**Formula 31.1:** serverless is cheaper than an always-on fleet costing F per month while monthly requests stay below

  V* = F ÷ (duration × per-second rate)

Against two ml.c7i.xlarge instances, V* is 195 million requests a month. CompanyASaaSProd is two orders of magnitude below it.

## 31.4 The decision: async, because of the VPC

On price alone, serverless wins by a factor of 75. CompanyASaaSProd does not choose it. Serverless inference does not support VPC configuration or network isolation. CompanyASaaSProd's security baseline ([Chapter 52](52-security-and-compliance-costs.md)) requires that every model receiving invoice content runs in the VPC, without internet access. The GL features include supplier IDs, amounts and line descriptions, so the rule applies.

CompanyASaaSProd moves the GL classifier to **asynchronous inference on one ml.c7i.xlarge** in the VPC. It costs USD 156 a month instead of USD 1,645, which saves USD 1,489 a month or USD 17,866 a year. The extraction pipeline already waits on other asynchronous steps (OCR, [Chapter 14](14-document-ingestion-and-processing.md)), so a queued call with an S3 result fits it. CompanyB's 30-minute service level leaves minutes to spare.

Two points generalize beyond CompanyASaaSProd:

- **A compliance requirement is a hosting constraint, and its cost should be visible.** Here, the VPC rule costs USD 154 a month, the gap between async and serverless. Record that number next to the rule. [Chapter 52](52-security-and-compliance-costs.md) shows how to fund controls deliberately rather than by accident.
- **Batch transform is the right tool for re-scoring.** After a retrain, re-scoring 13 weeks of invoices for drift analysis ([Chapter 23](23-measuring-training-roi.md)) takes 3.1 instance-hours on ml.c7i.xlarge and costs USD 0.66. Do not point a backfill at the production endpoint.

The reranker shows where the options run out. It is a cross-encoder for the policy assistant, with an interactive 300 ms service level and 180,000 questions a month. On CPU it takes 900 ms, so serverless and CPU instances miss the SLO, and async does not fit an interactive feature. A GPU or AWS Inferentia instance is the only option that meets it. [Chapter 34](34-right-sizing-accelerated-instances.md) picks the instance, and [Chapter 35](35-autoscaling-and-scale-to-zero.md) decides how many.

## 31.5 Find what you are running, by option

Query 31.1 ([`sql/31-01-sagemaker-hosting-by-option.sql`](../ch31-sagemaker-inference/sql/31-01-sagemaker-hosting-by-option.sql)) reads CUR 2.0 and groups SageMaker AI inference spend by:

- hosting option (from the usage-type family: `Host`, `AsyncInf`, `ServerlessInf` and `ProvisionedConcurrency`, `Tsform`, `Hst:Data-Bytes`);
- instance type or memory size;
- endpoint or job (from `line_item_resource_id`).

Run it before any rightsizing work. An endpoint on a GPU instance type that serves a CPU model shows up here first.

```
hosting_option  instance_or_size  endpoint_or_job  usage_amount  cost_usd
     real-time      ml.g6.xlarge     gl-classifier       1460.00   1644.98
```

That is [SIMULATED OUTPUT], scaled to a full month.

## 31.6 Lab 31.1: Price the options and deploy a serverless endpoint

**Status:** [`inference_options.py`](../ch31-sagemaker-inference/inference_options.py), [`deploy_serverless.py`](../ch31-sagemaker-inference/deploy_serverless.py), [`snapshot_batch5.py`](../ch31-sagemaker-inference/snapshot_batch5.py) and Query 31.1 are [TESTED-OFFLINE]: 6 tests, with botocore Stubber for `CreateModel`, `CreateEndpointConfig` and `CreateEndpoint`, fixture rows for the snapshot filter, and DuckDB for the SQL. The live deployment is [UNTESTED].

### Prerequisites

- Python 3.11 with [`requirements.txt`](../requirements.txt) installed.
- For the live step:
  - a model artifact in S3 and a compatible container image URI (for example, a SageMaker AI XGBoost image for your Region);
  - an execution role named `companyasaasprod-sagemaker-inference` that can read the artifact.
- Use a toy model trained on synthetic data, not CompanyASaaSProd's.

### Least-privilege permissions

[`iam-policy-lab-31-1.json`](../ch31-sagemaker-inference/iam-policy-lab-31-1.json) allows creating, describing, invoking and deleting only the model, endpoint configuration and endpoint named `companyasaasprod-gl-serverless`. It allows passing only the inference role, and only to SageMaker AI.

### Execution

```bash
cd ch31-sagemaker-inference
python3 -m pytest -q
python3 inference_options.py
python3 snapshot_batch5.py /tmp/batch5-check.json        # optional: re-download and compare
python3 deploy_serverless.py --model-data s3://BUCKET/gl/model.tar.gz --image IMAGE_URI \
  --role arn:aws:iam::ACCOUNT_ID:role/companyasaasprod-sagemaker-inference
aws sagemaker wait endpoint-in-service --endpoint-name companyasaasprod-gl-serverless --region us-east-1
```

After a few test invocations, compare `ModelLatency` and `OverheadLatency` in CloudWatch. The first call after an idle period shows the cold start in `OverheadLatency`.

### Expected output [SIMULATED OUTPUT]

```
arn:aws:sagemaker:us-east-1:111122223333:endpoint/companyasaasprod-gl-serverless
```

### Cost exposure

A serverless endpoint costs nothing while idle. A hundred test invocations at 2 GB cost well under USD 0.01. [`snapshot_batch5.py`](../ch31-sagemaker-inference/snapshot_batch5.py) downloads public price files, including the multi-gigabyte EC2 file, and costs nothing.

### Cleanup

```bash
python3 deploy_serverless.py --model-data x --image x --role x --delete
```

## 31.7 Verification checklist

- [ ] Every endpoint's instance type matches its model's hardware need. No CPU models on GPU instances.
- [ ] Each model's hosting option follows from its traffic shape, latency SLO and network requirements, and the reason is written down.
- [ ] The cost of any compliance constraint that rules out a cheaper option is recorded with the constraint.
- [ ] Backfills and re-scoring run as batch transform jobs, not against production endpoints.
- [ ] Query 31.1 runs monthly, and every endpoint has an owner and a feature tag.
