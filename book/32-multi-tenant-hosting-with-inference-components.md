# Chapter 32. Multi-Tenant Hosting with Inference Components

> **Field decision.** Dedicated or shared endpoints per tenant tier?

## 32.1 One model per tenant

[Chapter 31](31-sagemaker-ai-inference-options.md) moved CompanyASaaSProd's general-ledger (GL) classifier to an asynchronous endpoint on one ml.c7i.xlarge, which costs USD 156 a month. That is one global model, trained on every tenant's invoices.

Product now wants a GL model tuned to each tenant's chart of accounts. The reason is that a global model suggests "6100 Freight" to a tenant whose freight account is "5230 Inbound Logistics", and a reviewer fixes it. The proposal is 415 models: CompanyB, CompanyC, CompanyD and 412 long-tail tenants. Each model is a gradient-boosted classifier of about 25 MB [ILLUSTRATIVE].

The volumes are very uneven. CompanyB sends 600,000 requests a month, CompanyC 250,000 and CompanyD 50,000. The long tail shares the remaining 300,000 requests, and 353 of those tenants send fewer than 1,000 a month each. This is the same long-tail distribution that [Chapter 27](27-prompt-caching.md) used for tenant-context caching.

The question is not whether per-tenant models are a good idea; [Section 32.5](#325-is-the-per-tenant-model-worth-usd-197-a-month) prices that. The question is how to host 415 small models without paying for 415 idle endpoints.

## 32.2 Four ways to host many models

SageMaker AI offers three mechanisms. Each one decides who pays for idle capacity, and each one leaves a different trace in the bill.

| Mechanism | How it works | Bill shows | Cost of idle |
|---|---|---|---|
| **Dedicated endpoint per tenant** | One endpoint, config and model per tenant | One line per endpoint | Each tenant pays its own idle instance |
| **Multi-model endpoint (MME)** | One container serves many models from an S3 prefix. A model loads on its first request and is unloaded when memory runs short | One line for the endpoint | Shared; a request for an unloaded model waits for a *cold load* |
| **Inference components (ICs)** | Each model is a component on a shared endpoint, with reserved CPU cores, memory or accelerators per copy, and its own copy count and scaling | One line for the endpoint; resources per component in the API | Reserved but unused capacity on each copy, plus unplaced capacity on the instances |

Facts that limit the choice [MEASURED: SageMaker AI Developer Guide, retrieved 2026-12-10]:

- MMEs run on real-time endpoints only. They are not available for asynchronous or serverless inference.
- MMEs support VPC configuration, network isolation and autoscaling, and both CPU and GPU instances. They do not support data capture or Model Monitor.
- 415 serverless endpoints would exceed the limit of 50 serverless endpoints per Region, and serverless lacks VPC support anyway ([Chapter 31](31-sagemaker-ai-inference-options.md)).
- An IC reserves at least 128 MB of memory (`MinMemoryRequiredInMb`) and, if cores are set, at least 0.25 CPU core (`NumberOfCpuCoresRequired`) per copy [MEASURED: API reference, `InferenceComponentComputeResourceRequirements`].

## 32.3 Worked example: five hosting plans

[`tenant_hosting.py`](../ch32-inference-components/tenant_hosting.py) prices five plans. To estimate cold loads it replays one weekday of requests (55,300, in random order) through a least-recently-used cache sized to each instance's model memory. The real MME eviction policy is not documented in that detail, so the cold-load counts are estimates [ILLUSTRATIVE]. The cache sizes assume 4,500 MB of model memory on ml.c7i.xlarge (8 GiB) and 11,000 MB on ml.m7i.xlarge (16 GiB), after the operating system and the model server.

```bash
python3 ch32-inference-components/tenant_hosting.py
```

```
415 tenant GL models of 25 MB; SageMaker AI us-east-1 2026-12-10. Sizes [ILLUSTRATIVE].

  A dedicated async endpoint per tenant           $    64,831/month  no cold loads; 415 endpoints to run
  B one IC per tenant, 26 x ml.m7i.xlarge         $     4,593/month  bound by cores; no cold loads
  C MME 2 x ml.c7i.xlarge                         $       312/month  3,294 cold loads/day
  D MME 2 x ml.m7i.xlarge                         $       353/month 829 cold loads/day, CompanyB 2
  E ICs for named tenants + MME 2 x c7i for tail  $       666/month  3,277 cold loads/day
```

Read the table from the top:

- **Plan A** keeps [Chapter 31](31-sagemaker-ai-inference-options.md)'s design and multiplies it by 415: 415 × USD 0.214 × 730 hours. Asynchronous endpoints can scale to zero, but a tenant with 126 requests a month spread over 22 weekdays would start and stop an instance many times a day. The plan also runs 415 endpoints, which is an operations cost the bill does not show.
- **Plan B** puts every model on one endpoint as its own IC. The smallest legal reservation, 0.25 cores per copy, needs 104 cores for 415 copies, so the plan is bound by cores, not memory: 26 ml.m7i.xlarge instances. The instances are almost entirely idle, because the reservation is per copy, not per request.
- **Plans C and D** are MMEs. The larger memory of ml.m7i.xlarge holds 440 models per instance against 180, which cuts cold loads by three quarters for USD 41 a month more. Each instance holds every model it has served that day. The 829 cold loads are mostly first loads of long-tail models. CompanyB's two cold loads are its first request on each instance.
- **Plan E** is the "tier" reflex: give the named tenants isolated ICs and put the tail on a cheaper MME. It costs almost twice as much as plan D and has four times the cold loads, because the tail's MME is now the small one.

### Formula 32.1: attributing an IC endpoint

An IC endpoint bills one instance line. The components on it can be charged by what they reserve:

```
share_i = endpoint cost × copies_i × hours_i × max(cores_i / endpoint cores, MiB_i / endpoint MiB) / 730
platform idle = endpoint cost − Σ share_i
```

For plan E's IC endpoint (2 × ml.m7i.xlarge, USD 353 a month, 8 cores and 30,000 MiB usable), CompanyB runs 2 copies of 1 core and 1,024 MiB, CompanyC 1 copy of the same, and CompanyD 1 copy of 0.5 cores and 512 MiB [ILLUSTRATIVE]. `ic_attribution()` gives:

| Component | Copies × reserved | Monthly share |
|---|---|---|
| CompanyB | 2 × 1 core | USD 88.25 |
| CompanyC | 1 × 1 core | USD 44.13 |
| CompanyD | 1 × 0.5 core | USD 22.06 |
| Platform idle | 4.5 of 8 cores unreserved | USD 198.56 |

The larger dimension (cores or memory) wins, because a copy that reserves either one blocks placement. Idle goes to the platform, as in [Chapter 13](13-cost-categories-and-split-cost-allocation.md), so it stays visible instead of disappearing into tenant shares.

### Formula 32.2: attributing an MME

An MME has nothing reserved per model. The bill has one line, and CloudWatch reports cache metrics per endpoint, not per model. So the split must come from the application: the caller logs the tenant and `TargetModel` for every invocation, and Query 32.1 divides the endpoint's monthly cost by invocation share.

```
share_i = endpoint cost × invocations_i / Σ invocations
```

Cold loads are reported per tenant but not charged. A long-tail tenant causes most of them, but charging cold loads would make the smallest tenants pay most per request for a cost the platform chose.

## 32.4 The decision: one MME, and promote a tenant only for a reason

CompanyASaaSProd hosts all 415 GL models on one MME of 2 × ml.m7i.xlarge (plan D), for USD 353 a month, in the VPC.

The cold-load cost is latency, not money. A 25 MB gradient-boosted model loads from S3 in roughly 1.2 seconds [ILLUSTRATIVE; measure it in Lab 32.1]. The classifier's SLO is 2,000 ms ([Chapter 31](31-sagemaker-ai-inference-options.md)), so a request that waits for a cold load still meets it. About 1.5 percent of requests wait.

A tenant moves to its own IC only when one of these is true, and the reason is written down:

1. Its contract forbids a cold load on any request, or its p99 `ModelLoadingWaitTime` would breach its SLO.
2. Its traffic is large enough that it needs its own scaling policy.
3. Its model needs different hardware from the rest (for example, a GPU).

None of these holds today. CompanyB has two cold loads a day, and those are first loads. Tiering by contract tier alone (plan E) would cost USD 313 a month more and make latency worse for the tail.

The answer to the field decision is therefore: shared, until a measured SLO or a hardware need says dedicated. Tier is a reason to watch a tenant's metrics, not a reason to isolate it.

## 32.5 Is the per-tenant model worth USD 197 a month?

Plan D costs USD 353 a month, against USD 156 for the single global model on [Chapter 31](31-sagemaker-ai-inference-options.md)'s async endpoint. The MME cannot be asynchronous, so the change also moves the classifier back to real-time. The difference is USD 197 a month.

At USD 3 per review ([Chapter 4](04-the-running-workload-companyasaasprod.md)), the per-tenant models must avoid 66 reviews a month to pay for themselves. CompanyASaaSProd sends about 11,700 extractions a month to review after [Chapter 25](25-model-selection-and-routing.md), so 66 is 0.56 percent of them. Alternatively, they must avoid 6.6 escapes at USD 30 each.

That is a small bar, but it is a bar. The per-tenant rollout goes through the [Chapter 22](22-cost-of-experimentation-and-evaluation.md) canary with "reviews avoided per month ≥ 66" as its success criterion, and the MME is built only if the canary passes.

## 32.6 Find who uses the shared endpoint

Query 32.1 allocates the MME's hosting and data cost to tenants by invocation share. It joins the CUR to the application's request log, `${requests_table}`, with one row per day, endpoint and `TargetModel`.

```sql
-- excerpt; full query in ch32-inference-components/sql/32-01-mme-cost-by-tenant.sql
SELECT u.endpoint, u.tenant_id, u.invocations, u.cold_loads,
       ROUND(1.0 * u.invocations / t.all_invocations, 6)        AS invocation_share,
       ROUND(c.cost_usd * u.invocations / t.all_invocations, 4) AS allocated_usd
FROM usage u JOIN totals t ON t.endpoint = u.endpoint JOIN endpoint_cost c ON c.endpoint = u.endpoint
ORDER BY allocated_usd DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

The total of `allocated_usd` must equal the endpoint's CUR cost for the month. If the request log misses invocations (for example, a caller that does not log), every logged tenant's share is inflated. Reconcile the log's monthly count with CloudWatch `Invocations` for the endpoint, and treat a difference above 1 percent as you treated unattributed cost in Chapter 12.

## 32.7 Lab 32.1: Deploy the GL MME and read its cache metrics

### Prerequisites

- Python 3.11+, boto3, and the AWS CLI v2, in us-east-1.
- An execution role `companyasaasprod-sagemaker-inference` with read access to the model prefix.
- An S3 prefix holding one `<tenant>.tar.gz` per tenant, a container image that supports multi-model mode, and VPC subnets and a security group.

### Least-privilege permissions

[`ch32-inference-components/iam-policy-lab-32-1.json`](../ch32-inference-components/iam-policy-lab-32-1.json) allows create, describe, invoke and delete actions only on the resources named `companyasaasprod-gl-mme`. It also allows `cloudwatch:GetMetricData`, which does not support resource-level permissions, and `iam:PassRole` for the inference role, passed to SageMaker only.

### Execution

```python
import boto3, mme_lab
sm = boto3.client("sagemaker", region_name="us-east-1")
arn = mme_lab.deploy_mme(sm, name="companyasaasprod-gl-mme", image=IMAGE_URI,
                         s3_prefix="s3://companyasaasprod-models/gl/", role_arn=ROLE_ARN,
                         subnets=["subnet-..."], security_groups=["sg-..."])
rt = boto3.client("sagemaker-runtime", region_name="us-east-1")
body, log_row = mme_lab.invoke(rt, "companyasaasprod-gl-mme", "t-companyb", payload) # append log_row to the request log
```

After a day of traffic, read the cache metrics (Lab 32.1):

```bash
./ch32-inference-components/mme_metrics.sh companyasaasprod-gl-mme
```

`mme_lab.ic_spec()` builds the `create_inference_component` request that [Section 32.4](#324-the-decision-one-mme-and-promote-a-tenant-only-for-a-reason) would use to promote a tenant. Its tags carry the tenant, so Formula 32.1 can be applied from `DescribeInferenceComponent` output.

Status: [`mme_lab.py`](../ch32-inference-components/mme_lab.py) [TESTED-OFFLINE] with botocore Stubber, which also validates the IC request against the API model; [UNTESTED] against AWS. [`mme_metrics.sh`](../ch32-inference-components/mme_metrics.sh) [UNTESTED].

### Expected output [SIMULATED OUTPUT]

```
-------------------------------
|        GetMetricData        |
+---------+-------------------+
|  hit    |  0.985            |
|  wait   |  1184000.0        |
|  loaded |  412.0            |
+---------+-------------------+
```

`hit` is the cache-hit ratio (1.5 percent cold), `wait` is p99 `ModelLoadingWaitTime` in microseconds (1.18 s), and `loaded` is the maximum number of loaded models.

### Cost exposure

Two ml.m7i.xlarge instances cost USD 0.484 an hour, or USD 11.62 a day. Data processed costs USD 0.016 per GB each way. Delete the endpoint the same day.

### Cleanup

```python
mme_lab.teardown(sm, "companyasaasprod-gl-mme")
```

## 32.8 Verification checklist

- [ ] Every multi-model or multi-component endpoint has a written attribution rule (Formula 32.1 or 32.2), and idle capacity goes to a named platform owner.
- [ ] The MME request log reconciles with CloudWatch `Invocations` to within 1 percent each month.
- [ ] Each tenant on a dedicated endpoint or IC has a recorded reason: SLO, scaling or hardware, not tier alone.
- [ ] p99 `ModelLoadingWaitTime` is alarmed against the tightest SLO of any tenant on the MME.
- [ ] Per-tenant models passed a canary that proved enough avoided reviews to cover their extra hosting cost.
