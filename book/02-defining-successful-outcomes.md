# Chapter 2. Defining a Successful Business Outcome

> **Field decision.** What exactly is a success, a failure, and an escape for this workload, and where is each one recorded so that it can be counted per tenant, per model, and per period?

## 2.1 From "it works" to a countable event

The denominator of CPSO must be an event, not an opinion. An event has four properties:

1. **A name** in a controlled vocabulary (`invoice_posted`, `policy_question_answered`, `exception_resolved`).
2. **A timestamp** from a system of record, not from the model call.
3. **Attribution keys**: tenant, plan, feature, model, and a trace identifier.
4. **A status** that is one of a small, closed set.

If any of these is missing, the event cannot be joined to cost ([Chapter 12](12-joining-telemetry-to-the-bill.md)) and cannot be trusted in a review.

CompanyASaaSProd's first attempt at a success definition was "the extraction model returned valid JSON." It was easy to measure and nearly useless: valid JSON with the wrong invoice total is a failure that costs more than an outright error, because someone pays the wrong amount. The definition that survived review is:

> **`invoice_posted`**: A supplier invoice that is extracted, validated, and posted to the tenant's ERP with correct header and line-item values, within the tenant's SLA, and is not reversed within 30 days.

Notice three choices in that sentence. It counts at the point of business value (posting), not at the model call. It includes the latency gate (within SLA). And it makes success *provisional* for 30 days, because some errors are only found when a supplier calls about a short payment.

## 2.2 Status vocabulary

Every submitted unit of work ends in exactly one terminal status. CompanyASaaSProd uses four, plus one late-arriving correction:

| Status | Meaning | Counts as success? | Cost implications |
|---|---|---|---|
| `Succeeded` | Posted without human touch, within SLA | Yes (provisional) | Model and platform cost only |
| `HumanReviewed` | Posted after an AP specialist corrected or confirmed it, within SLA | Yes (provisional) | Adds review labor |
| `Failed` | Not posted within SLA, or rejected | No | All cost incurred, no outcome |
| `Escaped` (late event) | A previously successful invoice reversed within 30 days | Converts a prior success to failure | Adds rework cost |

`HumanReviewed` counts as a success because the customer received what they paid for. It is tracked separately because it is the most expensive path to success, and because the share of work taking that path (the *human review rate*) is the single most sensitive input to CompanyASaaSProd's CPSO ([Chapter 3](03-ai-unit-economics.md)).

## 2.3 The four gates as SLOs

Each gate in [Chapter 1](01-the-one-decision.md) becomes a service level objective with a measurement method.

**Quality.** CompanyASaaSProd measures quality in two layers. Online, a deterministic validator checks arithmetic (line totals sum to the invoice total, tax computed correctly), supplier master-data matches, and purchase-order matches. Offline, a 0.5 percent stratified sample is double-keyed by humans each week to estimate the *escape rate*: invoices that passed validation but were wrong. The online validator decides the status; the offline sample calibrates the escape rate used in forecasts until the 30-day reversal data arrives.

**Latency.** The clock starts when the invoice lands in the tenant's intake mailbox or S3 prefix, not when the model is called, and stops at ERP acknowledgment. The SLO is per item ("each invoice within 4 business hours"), not a percentile, because the contract is per item. The model's own p95 latency is an engineering metric that feeds the gate; it is not the gate.

**Reliability.** An outcome that required an operator to replay a dead-letter queue message counts as `Failed` for CPSO purposes even if it was eventually posted within SLA. This is a deliberate choice: it puts the cost of fragile pipelines into the metric instead of into an on-call engineer's evening.

**Security.** Security failures are rare and binary. CompanyASaaSProd records any outcome processed during a confirmed security control failure (for example, a tenant-isolation defect) as `Failed`, and the incident's cost is attributed to the period. [Chapter 52](52-security-and-compliance-costs.md) covers the cost of the controls themselves.

## 2.4 Provisional and final CPSO

Because escapes arrive up to 30 days late, CompanyASaaSProd reports two numbers each month:

**Formula 2.1. Provisional and final success counts**

```
S_provisional(month) = count(Succeeded) + count(HumanReviewed)        at month end
S_final(month)       = S_provisional(month) - count(Escaped for that month's invoices)
                                                                       at month end + 30 days
CPSO_final(month)    = (C(month) + rework_cost(Escaped)) / S_final(month)
```

Escapes are attributed back to the month in which the invoice was originally posted, not the month the reversal was discovered. That keeps CPSO a property of the period's work. Finance teams accustomed to month-end close will ask why CPSO changes after close; the answer is that the business outcome itself was not final at close.

## 2.5 Emitting outcomes without a surprise CloudWatch bill

Outcome events must be cheap to record at CompanyASaaSProd's volume of 1.2 million invoices a month. The tempting design is to publish a CloudWatch custom metric per tenant. Do the arithmetic first.

CloudWatch custom metrics in `us-east-1` cost USD 0.30 per metric-month for the first 10,000 metrics, USD 0.10 for the next 240,000 [MEASURED, AWS Price List offer `AmazonCloudWatch`, usage type `CW:MetricMonitorUsage`, 2026-12-10]. A *metric* is each unique combination of namespace, metric name, and dimension values.

**Worked example 2.1 [ILLUSTRATIVE volumes, MEASURED prices].**

| Design | Dimensions | Unique metrics | Monthly metric cost |
|---|---|---|---|
| Tenant as dimension | Tenant (415) × Model (3) × 8 metric names | 9,960 | 9,960 × 0.30 = **USD 2,988** |
| Plan as dimension, tenant as log property | Plan (3) × Model (3) × 8 metric names | 72 | 72 × 0.30 = **USD 21.60** |

The second design keeps tenant identity in the log record as an EMF *property*, which CloudWatch Logs Insights can group by, without creating a billable metric per tenant. The log ingestion cost is the same in both designs: about 700 bytes per record × 1.2 million records ≈ 0.84 GB, at USD 0.50 per GB ingested in the Standard log class [MEASURED, usage type `DataProcessing-Bytes`, 2026-12-10], or roughly USD 0.42 a month.

**Rule:** a field becomes a metric dimension only if (a) it has fewer than about 20 values, and (b) someone will alarm on it. Everything else is a log property. Tenant-level dashboards come from Logs Insights or from the cost ledger in [Chapter 12](12-joining-telemetry-to-the-bill.md), not from per-tenant metrics.

The EMF record CompanyASaaSProd emits for each terminal status [TESTED-OFFLINE] ([`ch02-outcomes/outcome_emf.py`](../ch02-outcomes/outcome_emf.py)):

```json
{"_aws":{"Timestamp":1765353600000,"CloudWatchMetrics":[{"Namespace":"CompanyASaaSProd/Outcomes",
  "Dimensions":[["Service","Plan","OutcomeType","Model"]],
  "Metrics":[{"Name":"Submitted","Unit":"Count"},{"Name":"Succeeded","Unit":"Count"},
             {"Name":"HumanReviewed","Unit":"Count"},{"Name":"Failed","Unit":"Count"},
             {"Name":"LatencyMs","Unit":"Milliseconds"},{"Name":"InputTokens","Unit":"Count"},
             {"Name":"OutputTokens","Unit":"Count"},{"Name":"SlaMet","Unit":"Count"}]}]},
 "Service":"extraction","Plan":"enterprise","OutcomeType":"invoice_posted","Model":"claude-haiku-4-5",
 "Submitted":1,"Succeeded":1,"HumanReviewed":0,"Failed":0,
 "LatencyMs":5230,"InputTokens":6012,"OutputTokens":781,"SlaMet":1,
 "tenant_id":"t-companyb","invoice_id":"inv-000123","trace_id":"1-6758a1f2-3c4d5e6f7a8b9c0d1e2f3a4b",
 "attempts":1,"status":"Succeeded"}
```

Every record increments `Submitted` and exactly one status metric. Success rate and automation rate then fall out of CloudWatch metric math without any per-record arithmetic.

## 2.6 Lab 2.1: Emit outcome metrics and alarm on automation rate

**Status:** Python emitter [TESTED-OFFLINE]; CloudFormation template passes `cfn-lint` 1.62.0 and the inline Lambda handler was executed locally; stack deployment [UNTESTED].

### Prerequisites

- AWS CLI v2 configured for `us-east-1`.
- Python 3.11+ with `pytest` for the offline test.
- Permission to deploy the stack (policy below).

### Setup

```bash
cd ch02-outcomes
python3 -m pytest -q                      # 4 offline tests
aws cloudformation validate-template --template-body file://outcome-metrics.yaml
```

### Least-privilege permissions

[`ch02-outcomes/iam-policy-lab-2-1-deployer.json`](../ch02-outcomes/iam-policy-lab-2-1-deployer.json) scopes the deployer to one stack name (`companyasaasprod-ch02`), one log group, one function, alarms named `companyasaasprod-automation-rate-*`, and IAM roles named `companyasaasprod-ch02-*`. CloudFormation names the Lambda execution role `companyasaasprod-ch02-EmitterRole-<suffix>`, which matches. `cloudwatch:DescribeAlarms` is scoped to the same alarm names, and the Logs Insights query actions to the function's log group. `logs:DescribeLogGroups` and `cloudwatch:GetMetricData` are granted on `*`: this lab reads metrics by namespace and dimension, which no resource type covers ([Appendix A](56-appendix-a-iam-policy-reference.md)). The Lambda execution role in the template may write only to its own log group.

### Execution

```bash
aws cloudformation deploy \
  --stack-name companyasaasprod-ch02 \
  --template-file outcome-metrics.yaml \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides Plan=enterprise AutomationRateThreshold=0.93 \
  --region us-east-1

# Emit 500 synthetic records with a 95.5% straight-through rate
aws lambda invoke --function-name companyasaasprod-outcome-emitter \
  --cli-binary-format raw-in-base64-out \
  --payload '{"count": 500, "p_auto": 0.955}' /dev/stdout --region us-east-1

# After 2-3 minutes, read automation rate back with metric math
aws cloudwatch get-metric-data --region us-east-1 \
  --start-time $(date -u -d '-30 min' +%FT%TZ) --end-time $(date -u +%FT%TZ) \
  --metric-data-queries '[
   {"Id":"rate","Expression":"s/n","Label":"AutomationRate"},
   {"Id":"s","ReturnData":false,"MetricStat":{"Stat":"Sum","Period":1800,"Metric":{"Namespace":"CompanyASaaSProd/Outcomes","MetricName":"Succeeded","Dimensions":[{"Name":"Service","Value":"extraction"},{"Name":"Plan","Value":"enterprise"},{"Name":"OutcomeType","Value":"invoice_posted"},{"Name":"Model","Value":"claude-haiku-4-5"}]}}},
   {"Id":"n","ReturnData":false,"MetricStat":{"Stat":"Sum","Period":1800,"Metric":{"Namespace":"CompanyASaaSProd/Outcomes","MetricName":"Submitted","Dimensions":[{"Name":"Service","Value":"extraction"},{"Name":"Plan","Value":"enterprise"},{"Name":"OutcomeType","Value":"invoice_posted"},{"Name":"Model","Value":"claude-haiku-4-5"}]}}}]'
```

Then group by tenant without a tenant metric, in CloudWatch Logs Insights against `/aws/lambda/companyasaasprod-outcome-emitter`:

```
filter ispresent(tenant_id)
| stats sum(Submitted) as submitted, sum(Succeeded) as auto, sum(HumanReviewed) as reviewed
        by tenant_id
| display tenant_id, submitted, auto / submitted as automation_rate, reviewed / submitted as review_rate
```

### Expected output [SIMULATED OUTPUT]

```
{"emitted": 500}
...
"Label": "AutomationRate", "Values": [0.952], "StatusCode": "Complete"
```

Logs Insights returns three rows (t-companyb, t-companyc, t-companyd) with automation rates near 0.955. The values vary because the emitter is random.

### Cost exposure

Five custom metrics (one Plan × one Model × the five metric names the Lambda emitter publishes) at USD 0.30 per metric-month, prorated hourly: at most USD 1.50 for a full month. One metric-math alarm with three metrics; see the CloudWatch pricing page for alarm rates. Log ingestion for 500 records is well under 1 MB. Lambda invocations fall within typical free-tier allowances. Worst case if left running for a month without invoking: under USD 5.

### Cleanup

```bash
aws cloudformation delete-stack --stack-name companyasaasprod-ch02 --region us-east-1
aws cloudformation wait stack-delete-complete --stack-name companyasaasprod-ch02 --region us-east-1
```

Custom metrics cannot be deleted; they stop accruing charges after no new data points are published, and they expire from CloudWatch after 15 months.

## 2.7 Verification checklist

- [ ] Each outcome type has a one-page definition using [`ch02-outcomes/outcome-definition-template.md`](../ch02-outcomes/outcome-definition-template.md).
- [ ] Status vocabulary is closed, and every submitted unit ends in exactly one status.
- [ ] Escapes are recorded as late events and attributed to the original period.
- [ ] The latency clock starts at business intake, not at the model call.
- [ ] Operator-recovered outcomes are counted as failures for CPSO.
- [ ] No tenant, user, invoice, or trace identifier is used as a CloudWatch metric dimension.
- [ ] Metric count has been estimated before deployment (Worked example 2.1).
- [ ] Provisional and final CPSO are both reported, and the closing lag is documented.
