# Chapter 28. Batch Inference

> **Field decision.** Which workloads tolerate batch latency for a lower price?

## 28.1 Half price, no promise

Bedrock batch inference processes a JSONL file of requests asynchronously at half the on-demand token price. That is true for every model in the 2026-12-10 snapshot that offers batch, including Claude Haiku 4.5 at USD 0.55 and USD 2.75 per million input and output tokens [MEASURED]. What you give up is a completion time. The User Guide documents a job timeout (`timeoutDurationInHours`: 24 to 168 hours, default 24) but no expected duration. A job can sit in `Scheduled` and then run for hours.

[Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md) used that fact to decide which CompanyASaaSProd classes may use batch. Only work whose deadline is at least a day away qualifies:

- **Standard-plan invoices that arrive on a weekend.** The SLA clock starts Monday 08:00, so they are due Monday 12:00 ET.
- **[Chapter 22](22-cost-of-experimentation-and-evaluation.md)'s quarterly evaluation runs.** They have no business deadline.
- **[Chapter 16](16-embedding-pipeline-economics.md)'s embedding backfills.**

This chapter turns "may use batch" into an operating plan. It covers how to keep a deadline when the service does not promise one, how to size jobs, what to do with failures, and one case where on-demand with caching beats batch.

## 28.2 A deadline without a promise: the fallback

A batch job without a deadline needs no plan. A batch job with one needs a *fallback time*. At that time, you stop the job and send every unfinished record on demand. The fallback must leave enough time for the on-demand work to drain inside your quota ([Chapter 26](26-prompt-and-output-token-budgets.md), Formula 26.2), so place it before the Monday-morning peak, not inside it.

**Formula 28.1:** with N records, a share f still unfinished at the fallback time, and per-record costs c_batch and c_on-demand:

  expected cost = N × ((1 − f) × c_batch + f × c_on-demand)

The User Guide does not say whether records that were in flight when a job stopped are billed. Assume they are not, and check your bill after the first stop. If they are, add f × N × c_wasted.

CompanyASaaSProd's weekend plan:

| Job | Contents | Submitted | Fallback | Timeout |
|---|---|---|---|---|
| Saturday job | Saturday's Standard-plan arrivals | Sunday 00:00 ET | Monday 06:00 ET | 30 h |
| Sunday job | Sunday's arrivals | Monday 00:00 ET | Monday 06:00 ET | 24 h (the minimum) |

At 06:00 on Monday, `batch_job.at_fallback()` stops any job that is not finished. It lists every record without a successful output, including records whose output line carries an `error` object, and returns them for on-demand processing. The on-demand path runs the same validator and retry as every other invoice ([Chapter 25](25-model-selection-and-routing.md)). At [Chapter 26](26-prompt-and-output-token-budgets.md)'s quota, the worst case is all 8,000 of Sunday's records on demand, which takes about 35 minutes before Monday traffic starts.

```bash
python3 ch28-batch-inference/batch_planner.py
```

```
Weekend Standard-plan extraction: 70,307 records/month (~16,180 per weekend); all on demand $666/month
  fallback share   0%: $    333/month  (saving $333)
  fallback share   5%: $    350/month  (saving $316)
  fallback share  20%: $    400/month  (saving $266)
  fallback share 100%: $    666/month  (saving $0)
```

Prices are [MEASURED]. Volumes and fallback shares are [ILLUSTRATIVE].

The saving is small: USD 333 a month at best. That is CompanyASaaSProd's scale, not a property of batch. The plan's real value is that it is safe. In the worst case, when every job misses the fallback, CompanyASaaSProd pays exactly what it pays today and still meets the SLA. Measure f per model over a quarter of weekends. If it stays high, ask whether Monday's fallback is too early before blaming batch.

## 28.3 Sizing jobs

Batch has quotas per model: a minimum number of records per job, maximum records per job and per input file, a maximum input file size, and a maximum job size. The User Guide names them but gives no values. They vary by model, and some can be adjusted. [`quota_lookup.py`](../ch28-batch-inference/quota_lookup.py) reads your account's values from Service Quotas. `batch_planner.split_jobs()` uses them to split a workload into even jobs, and returns nothing when the volume is below the minimum.

Three sizing rules follow:

- **Below the minimum, use on demand.** A holiday weekend with little traffic may not fill a job. The plan must handle that case. Do not pad the job with dummy records, because they are billed.
- **Split by deadline, not by size.** One job per deadline group, as in the weekend plan, keeps the fallback simple. If a job is over the maximum, split it into even parts.
- **Watch the total across jobs.** Batch quotas also cap how many jobs can be submitted or in progress per model. A backfill that starts 40 jobs on a Friday can block Saturday's job. Give the deadline-bound jobs priority, and run backfills in the gaps.

## 28.4 Failures and attribution

Batch output arrives as one JSONL file per input file, plus a `manifest.json.out` with record counts and token counts. Each output line holds either `modelOutput` or an `error` object. Lines are not guaranteed to be in input order, so join on `recordId`. CompanyASaaSProd sets `recordId` to the invoice's `trace_id`, which makes it the join key to [Chapter 12](12-joining-telemetry-to-the-bill.md)'s ledger and [Chapter 22](22-cost-of-experimentation-and-evaluation.md)'s outcome events. Handling has three parts:

- **Error records** (for example `400` on a malformed input) go to the on-demand path with the unfinished records, and they are counted. A job whose error share exceeds 1 percent blocks the next weekend's submission until someone reviews it.
- **Validator failures** on successful records are handled the same way as on demand: one retry on demand, then human review. The retry rate is 2 percent ([Chapter 25](25-model-selection-and-routing.md)), so batching retries would gain little and add a second deadline.
- **Attribution.** Batch output has no invocation-log `requestMetadata` to join on. [Chapter 12](12-joining-telemetry-to-the-bill.md)'s ledger attributes a job's cost to traces from the manifest's token counts, priced at the batch rate and split by `recordId`. Tag every job (`app`, `feature`, `plan`), and check on your first job how its line items appear in CUR 2.0: the usage type ends in `_Batch-Units`, and the resource ID identifies the job or model. Query 28.1 ([`sql/28-01-batch-discount-realized.sql`](../ch28-batch-inference/sql/28-01-batch-discount-realized.sql)) reports, per model, the share of token spend that ran as batch and what it would have cost on demand.

## 28.5 When caching beats batch

Prompt caching does not apply to batch jobs ([Chapter 27](27-prompt-caching.md)). For a prompt with a large, reusable prefix, the two discounts compete.

**Formula 28.2:** for a record with a P-token cacheable prefix, D document tokens and O output tokens:

- batch: (P + D) × p_in ÷ 2 + O × p_out ÷ 2
- on demand with caching: P × (h × r_read + (1 − h) × r_write) + D × p_in + O × p_out

Set the two equal, and on demand with caching wins only when the prefix is longer than:

  P* = (D × (p_in − p_in,batch) + O × (p_out − p_out,batch)) ÷ (p_in,batch − cached rate)

For Claude Haiku 4.5 with 3,610 document tokens, 800 output tokens and 90 percent hits on 5-minute entries, P* is 13,351 tokens. CompanyASaaSProd's 6,200-token tenant prefix is well below it. Batch wins for weekend invoices even for CompanyC, whose weekend 1-hour hit rate is about 90 percent: USD 0.0076 against USD 0.0104 per record. A workload whose prompts carry a long manual or a large retrieved context, and only a short question and answer, is the opposite case.

## 28.6 Lab 28.1: Plan a weekend batch with a fallback

**Status:** [`batch_planner.py`](../ch28-batch-inference/batch_planner.py), [`batch_job.py`](../ch28-batch-inference/batch_job.py), [`quota_lookup.py`](../ch28-batch-inference/quota_lookup.py) and Query 28.1 are [TESTED-OFFLINE]: 6 tests, with botocore Stubber for `CreateModelInvocationJob`, `GetModelInvocationJob`, `StopModelInvocationJob` and `ListServiceQuotas`, fixture output lines, and DuckDB for the SQL. Live submission is [UNTESTED]. The quota values in the tests are fixtures, not AWS defaults.

### Prerequisites

- Python 3.11 with [`requirements.txt`](../requirements.txt) installed.
- For the live step: the [Chapter 16](16-embedding-pipeline-economics.md) batch service role (`companyasaasprod-bedrock-batch`) with [`iam-policy-batch-service-role-28.json`](../ch28-batch-inference/iam-policy-batch-service-role-28.json) attached, an S3 bucket in us-east-1, and model access to Claude Haiku 4.5.
- Enough synthetic invoices to meet your account's minimum records per job, from [`quota_lookup.py`](../ch28-batch-inference/quota_lookup.py).

### Least-privilege permissions

[`iam-policy-lab-28-1.json`](../ch28-batch-inference/iam-policy-lab-28-1.json) allows creating, reading, stopping and listing batch jobs for Claude Haiku 4.5, passing only the batch service role to Bedrock, staging files under `extraction-weekend/`, and reading Service Quotas. The service role can read and write only that prefix.

### Execution

```bash
cd ch28-batch-inference
python3 -m pytest -q
python3 batch_planner.py
python3 quota_lookup.py --model "Claude Haiku 4.5"
# live: write records with batch_job.record()/write_jsonl(), upload to s3://BATCH_BUCKET/extraction-weekend/in/,
# then submit and, at your fallback time, call at_fallback() with the output lines you have.
```

### Expected output [SIMULATED OUTPUT]

```
[
  {"name": "Minimum number of records per batch inference job for Claude Haiku 4.5", "value": ..., "adjustable": ...},
  {"name": "Records per batch inference job for Claude Haiku 4.5", "value": ..., "adjustable": ...},
  ...
]
```

Your account's values replace the dots. At the fallback, `at_fallback()` returns a record like this:

```
{"status": "InProgress", "stopped": true, "succeeded": 7410, "errors": 12, "redrive_on_demand": [...], "fallback_share": 0.0861}
```

### Cost exposure

At batch rates, a job of N extraction records costs about N × USD 0.0047, so a 1,000-record lab job costs about USD 5. Records sent on demand after a stop cost twice that. S3 storage for the files is negligible. Use the smallest job your minimum allows.

### Cleanup

Delete `s3://BATCH_BUCKET/extraction-weekend/` when you finish. A stopped job needs no other cleanup, and its record stays in `ListModelInvocationJobs`.

## 28.7 Verification checklist

- [ ] Every batch workload has either no deadline or a fallback time with an on-demand drain sized to quota.
- [ ] The fallback share f is measured per model and reviewed quarterly against Formula 28.1.
- [ ] Job sizes come from this account's Service Quotas, and volumes below the minimum go on demand.
- [ ] `recordId` is the trace ID, error records are re-driven and counted, and jobs are tagged.
- [ ] For prompts with long reusable prefixes, Formula 28.2 is checked before choosing batch over caching.
- [ ] Query 28.1 shows the expected batch share per model each month.
