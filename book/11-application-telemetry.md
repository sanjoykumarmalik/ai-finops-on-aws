# Chapter 11. Application Telemetry with Tenant Context

> **Field decision.** Which identifiers become metric dimensions, and which stay in logs and traces?

## 11.1 The bill knows dollars; only you know outcomes

[Chapter 10](10-attributing-bedrock-usage.md) got Bedrock cost onto the bill by feature, by plan, and for a few tenants. Everything finer comes from your own telemetry. Which tenant sent this request? Which invoice was it for? Did the invoice post? Only the application knows. CompanyASaaSProd's telemetry has three jobs, and each has a different destination:

| Job | Question | Destination | Cardinality it tolerates |
|---|---|---|---|
| **Operate** | Are we within quota, latency, and error budgets right now? | CloudWatch metrics | Low (tens to hundreds of series) |
| **Attribute** | Which tenant and trace consumed these tokens? | Bedrock invocation logs (`requestMetadata`) and application logs | Unlimited |
| **Explain** | Why did this request cost four times the median? | Traces (spans) | Unlimited, but usually sampled |

The mistake this chapter prevents is using the wrong destination for a job, and the most expensive version of it is putting tenant or trace IDs into metric dimensions.

## 11.2 One context, propagated once

Tenant context is set once, where the request enters the system, and carried everywhere else by the tracing library. CompanyASaaSProd uses OpenTelemetry *baggage* for four keys: `tenant_id`, `plan`, `feature`, `outcome_type`. The trace ID comes from the active span. Every model call reads all five from context, never from function arguments, so no code path can forget them.

`genai_telemetry.converse()` in [`ch11-telemetry/`](../ch11-telemetry/) makes the rule hard to break. It refuses to call Bedrock when the context is missing:

```python
with tenant_context(tenant_id="t-companyd", plan="starter", feature="assistant",
                    outcome_type="policy_question_answered"):
    converse(brt, model_id="us.amazon.nova-lite-v1:0", messages=msgs)
# outside a tenant_context(): RuntimeError, no unattributable call
```

From that one context, each call writes three records that share `tenant_id` and `trace_id`:

1. **An OpenTelemetry span** following the GenAI semantic conventions.
2. **One EMF log line** whose dimensions are only `Feature`, `Plan`, and `Model`.
3. **Bedrock `requestMetadata`** that lands in the model invocation log, which [Chapter 12](12-joining-telemetry-to-the-bill.md) joins to the bill.

CompanyASaaSProd uses the X-Ray trace ID format (`1-<8 hex>-<24 hex>`) everywhere, because it is what AWS services and the X-Ray console display. An OTel 128-bit trace ID converts to it directly.

## 11.3 GenAI spans, and the cached-token trap

The OpenTelemetry GenAI semantic conventions define the span for a model call. Their status is still "Development", so pin the version you emit. The span name is `{gen_ai.operation.name} {gen_ai.request.model}`, for example `chat us.amazon.nova-lite-v1:0`, with kind `CLIENT`. The attributes CompanyASaaSProd sets:

| Attribute | Requirement | CompanyASaaSProd value |
|---|---|---|
| `gen_ai.operation.name` | Required | `chat` |
| `gen_ai.provider.name` | Required | `aws.bedrock` (well-known value) |
| `gen_ai.request.model` | Conditionally required | Model ID or inference profile ID/ARN as sent |
| `gen_ai.usage.input_tokens` | Recommended | See below |
| `gen_ai.usage.output_tokens` | Recommended | `usage.outputTokens` |
| `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_write.input_tokens` | Recommended when non-zero | `usage.cacheReadInputTokens`, `usage.cacheWriteInputTokens` |
| `gen_ai.response.finish_reasons` | Recommended | `[stopReason]` |
| `error.type` | Conditionally required | AWS error code, such as `ThrottlingException` |
| `app.tenant_id`, `app.plan`, `app.feature`, `app.outcome_type` | CompanyASaaSProd | From baggage |

**The trap.** The conventions say `gen_ai.usage.input_tokens` "SHOULD include cached tokens." Bedrock's Converse response does the opposite. `usage.inputTokens` excludes cache reads and writes, which are reported separately in `cacheReadInputTokens` and `cacheWriteInputTokens` (botocore 1.44.22 `TokenUsage`). A dashboard that multiplies the convention's `input_tokens` by the input price overstates cost whenever caching works. Claude Haiku 4.5 cache reads cost USD 0.11 per million tokens, a tenth of the USD 1.10 input rate ([Chapter 6](06-pricing-data-you-can-reproduce.md) snapshot). CompanyASaaSProd sets the convention-compliant total on the span and keeps the three billable components separate:

```
gen_ai.usage.input_tokens            = inputTokens + cacheReadInputTokens + cacheWriteInputTokens
app.bedrock.input_tokens_uncached    = inputTokens       (input rate)
gen_ai.usage.cache_read.input_tokens = cacheReadInputTokens   (cache-read rate)
gen_ai.usage.cache_write.input_tokens= cacheWriteInputTokens  (cache-write rate)
```

You can get the same span from auto-instrumentation. The OpenTelemetry botocore instrumentation and the AWS Distro for OpenTelemetry include Bedrock Runtime support. If you use them, check which token convention your version emits before you build cost views on it, and add the `app.*` attributes with a span processor that reads baggage.

## 11.4 Metrics versus logs: what a dimension costs

Classic CloudWatch custom metrics bill per metric-month, and "CloudWatch treats each unique combination of dimensions as a separate metric." Charges are "prorated by the hour," so a series that reports in *h* hours of a month costs *h*/730 of a metric-month. The tiers in us-east-1 (Price List `CW:MetricMonitorUsage`, offer 20261208053522) are USD 0.30 for the first 10,000 metric-months, 0.10 for the next 240,000, 0.05 for the next 750,000, and 0.02 above that.

Every dimension multiplies the series count. A field that identifies a tenant multiplies it by the number of active tenants. A field that identifies a request creates a metric per request.

[`cardinality_cost.py`](../ch11-telemetry/cardinality_cost.py) prices three dimension designs for CompanyASaaSProd's 1.52 million model calls per month, with 7 metrics per call record [ILLUSTRATIVE volumes, MEASURED prices]:

```
Classic custom-metric design        metric-months   USD/month
A  Feature x Plan x Model                      63       18.90
B  + TenantId                               2,038      611.50
C  + TraceId                               14,575    3,457.53
EMF records (logs), 3-month retention        1.22 GB        0.72
OTel metrics with TenantId label            16.07 GB        8.04
```

Design B costs 32 times design A and answers a question that the logs already answer. Design C costs about a quarter of CompanyASaaSProd's monthly Claude Haiku bill, and its metrics are useless: no alarm or dashboard can use a series that exists for one hour.

Logs are cheap for this. The same 1.52 million EMF records with `tenant_id` and `trace_id` as *properties* are 1.22 GB, about USD 0.72 a month at USD 0.50 per GB ingested plus three months of storage at USD 0.03 per GB-month. CloudWatch Logs Insights aggregates them by tenant on demand. EMF still creates the design-A metrics, so the USD 18.90 applies on top.

**OpenTelemetry metrics change the arithmetic.** CloudWatch's OTel metrics ingestion is billed at USD 0.50 per GB, "not the number of unique metric series" (CloudWatch User Guide, "OTel metrics pricing and storage"; Price List `CW:OTEL:Bytes`). A `tenant_id` label costs bytes, not series: about USD 8 a month for CompanyASaaSProd under the assumptions in the script. If you send OTel metrics, a tenant label is affordable. A trace-ID label is still pointless.

**CompanyASaaSProd's rule:**

| Identifier | Metric dimension or label | Log property | Span attribute | `requestMetadata` |
|---|---|---|---|---|
| `feature`, `plan`, model | Yes | Yes | Yes | Yes |
| `outcome_type`, status | Yes (outcome metrics, [Chapter 2](02-defining-successful-outcomes.md)) | Yes | Yes | `outcome_type` only |
| `tenant_id` | Only with OTel per-GB metrics; never on classic metrics | Yes | Yes | Yes |
| `trace_id`, `request_id`, invoice ID | Never | Yes | Native | `trace_id` only |
| Prompt or document text | Never | Never | Never (default `NO_CONTENT`) | Never |

## 11.5 What AWS already measures

Before building metrics, use the ones you get for free. Amazon Bedrock publishes per-model metrics in the `AWS/Bedrock` namespace with the `ModelId` dimension, including `Invocations`, `InvocationLatency`, `InvocationClientErrors`, `InvocationServerErrors`, `InvocationThrottles`, `InputTokenCount`, `OutputTokenCount`, `CacheReadInputTokenCount`, `CacheWriteInputTokenCount`, `TimeToFirstToken`, and `EstimatedTPMQuotaUsage` (Amazon Bedrock User Guide, "Monitor Amazon Bedrock with CloudWatch," retrieved 2026-12-10). CompanyASaaSProd's dashboard (Lab 11.2) uses them as the account-level truth and its own `CompanyASaaSProd/GenAI` metrics for the feature and plan split. Check with `aws cloudwatch list-metrics --namespace AWS/Bedrock` which `ModelId` values appear when you call through inference profiles.

`InvocationThrottles` is a cost metric too. Bedrock reserves input tokens plus `max_tokens` against your tokens-per-minute quota when it admits a request ([Chapter 8](08-account-structure.md)). A throttled request your gateway retries consumes latency budget, and if the retry runs after partial streaming it consumes tokens.

## 11.6 Traces are for explanation, not accounting

X-Ray in us-east-1 charges USD 5.00 per million traces stored and USD 0.50 per million traces retrieved (Price List `USE1-XRay-TracesStored`, `USE1-XRay-TracesAccessed`, offer 20261125150034). CloudWatch Transaction Search indexes spans at USD 0.75 per million (`USE1-XRay-Spans-Indexed`). Recording every one of CompanyASaaSProd's roughly 1.43 million traces a month would cost about USD 7. That is affordable, but most teams sample, and a sampled source cannot be summed into cost.

Use the trace to explain a single expensive request: the retry chain, the 40,000-token context that a retriever built, the agent's tool loop. Use the unsampled invocation log to account for cost. [Chapter 12](12-joining-telemetry-to-the-bill.md) makes the invocation log the accounting source, and [Chapter 42](42-controlling-agent-loops.md) uses traces to debug agent loops.

## 11.7 Worked example: one assistant question, three records

A CompanyD user asks the policy assistant a question. The gateway calls Nova Lite with a 3,200-token prompt, 2,000 tokens of which hit the prompt cache [SIMULATED OUTPUT]:

**Span** (abridged):

```
name: chat us.amazon.nova-lite-v1:0           kind: CLIENT
gen_ai.provider.name: aws.bedrock             gen_ai.operation.name: chat
gen_ai.usage.input_tokens: 3200               gen_ai.usage.cache_read.input_tokens: 2000
app.bedrock.input_tokens_uncached: 1200       gen_ai.usage.output_tokens: 90
app.tenant_id: t-companyd app.plan: starter   app.feature: assistant
```

**EMF record** (Feature, Plan, Model are dimensions; tenant and trace are properties):

```json
{"Feature":"assistant","Plan":"starter","Model":"amazon.nova-lite-v1","Calls":1,
 "InputTokens":1200,"OutputTokens":90,"CacheReadInputTokens":2000,"CacheWriteInputTokens":0,
 "LatencyMs":812,"Errors":0,"tenant_id":"t-companyd","trace_id":"1-82b07c88-db8ed5f47954df2339be28b1", ...}
```

**Invocation log** (`requestMetadata`, written by Bedrock):

```json
{"app":"companyasaasprod","tenant_id":"t-companyd","plan":"starter","feature":"assistant",
 "outcome_type":"policy_question_answered","trace_id":"1-82b07c88-db8ed5f47954df2339be28b1"}
```

All three carry the same trace ID. If the user then marks the answer helpful, [Chapter 2](02-defining-successful-outcomes.md)'s outcome event carries it too, and [Chapter 12](12-joining-telemetry-to-the-bill.md) can compute the cost of that successful outcome.

## 11.8 Lab 11.1: Instrument a Converse call

**Status:** [`genai_telemetry.py`](../ch11-telemetry/genai_telemetry.py), [`cardinality_cost.py`](../ch11-telemetry/cardinality_cost.py) [TESTED-OFFLINE] with botocore Stubber and the OpenTelemetry SDK in-memory exporter (5 tests). Live call [UNTESTED].

### Prerequisites

- Python 3.11 or later; `pip install -r requirements.txt` (adds `opentelemetry-sdk`).
- Bedrock access to Amazon Nova Lite in us-east-1 through the `us.` inference profile.

### Least-privilege permissions

[`ch11-telemetry/iam-policy-lab-11-1.json`](../ch11-telemetry/iam-policy-lab-11-1.json) allows `bedrock:InvokeModel` on the Nova Lite inference profile and foundation model only, plus the stack, dashboard, and Logs Insights permissions for Lab 11.2. Replace `ACCOUNT_ID`.

### Execution

```bash
cd ch11-telemetry
python3 -m pytest -q                       # offline
python3 cardinality_cost.py                # offline
python3 genai_telemetry.py --tenant-id t-companyd --plan starter --feature assistant # live
```

### Expected output [SIMULATED OUTPUT]

The live run prints one EMF JSON line and one span as JSON from the console exporter. The span's `app.tenant_id` and the EMF `tenant_id` match, and the EMF `trace_id` equals the span's trace ID in X-Ray format. With invocation logging enabled (Lab 4.1), the invocation log record shows the same `trace_id` in `requestMetadata` within a few minutes.

### Cost exposure

One Nova Lite call of about 30 input and 60 output tokens: under USD 0.0001.

### Cleanup

None. The lab creates no resources.

## 11.9 Lab 11.2: Dashboard and saved queries

[`telemetry-dashboard.yaml`](../ch11-telemetry/telemetry-dashboard.yaml) creates a CloudWatch dashboard and three saved Logs Insights queries: tokens by tenant from EMF, tokens by tenant from invocation logs, and Bedrock calls with no `tenant_id`. Status: cfn-lint clean [TESTED-OFFLINE]; deployment [UNTESTED].

### Prerequisites

- The gateway's application log group (default `/companyasaasprod/ai-gateway`, with Lab 11.1's EMF records) and the Bedrock invocation log group (default `/companyasaasprod/bedrock/invocations`) exist. Both are template parameters.
- AWS CLI v2 in `us-east-1`.

### Least-privilege permissions

[`ch11-telemetry/iam-policy-lab-11-2.json`](../ch11-telemetry/iam-policy-lab-11-2.json) allows CloudFormation on the `companyasaasprod-genai-telemetry` stack, the dashboard actions on `companyasaasprod-*` dashboards, and the saved-query actions, which have no resource type and so use `"Resource": "*"`.

### Execution

```bash
aws cloudformation deploy --stack-name companyasaasprod-genai-telemetry \
  --template-file ch11-telemetry/telemetry-dashboard.yaml --region us-east-1
aws logs describe-query-definitions --query-definition-name-prefix companyasaasprod/finops/ \
  --region us-east-1 --query 'queryDefinitions[].name' --output text
```

### Expected output [SIMULATED OUTPUT]

```
Successfully created/updated stack - companyasaasprod-genai-telemetry
companyasaasprod/finops/invocation-logs-by-tenant	companyasaasprod/finops/tokens-by-tenant	companyasaasprod/finops/unattributed-bedrock-calls
```

The dashboard `companyasaasprod-genai-cost-telemetry` appears under CloudWatch, Dashboards.

### Cost exposure

The free tier covers three custom dashboards with up to 50 metrics each per month; beyond that, a per-dashboard monthly charge applies (CloudWatch pricing page, Dashboards tab). Logs Insights queries are charged per GB scanned (USD 0.005 per GB scanned in us-east-1, Price List `USE1-DataScanned-Bytes`). Saved query definitions are free.

### Cleanup

`aws cloudformation delete-stack --stack-name companyasaasprod-genai-telemetry --region us-east-1`.

Run the **unattributed calls** query every week. Any row is a code path that bypassed the gateway, and its cost will land in [Chapter 12](12-joining-telemetry-to-the-bill.md)'s residual.

## 11.10 Verification checklist

- [ ] Tenant context is set once at the edge and propagated by the tracing library, not by function arguments.
- [ ] The gateway refuses model calls without tenant context.
- [ ] Spans, EMF records, and `requestMetadata` share one trace ID format.
- [ ] Cached and uncached input tokens are recorded separately.
- [ ] No classic CloudWatch metric has a tenant, trace, request, or document dimension. You checked with `aws cloudwatch list-metrics --namespace CompanyASaaSProd/GenAI`.
- [ ] Prompt and completion content capture is off in production spans.
- [ ] The unattributed-calls query returns no rows.
- [ ] You know your sampling rate, and nobody sums sampled traces into cost.
