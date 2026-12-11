# Chapter 12. Joining Telemetry to the Bill: The Transaction Cost Ledger

> **Field decision.** How much unexplained difference between telemetry and the bill do we accept, and where does the unexplained cost go?

## 12.1 Two incomplete truths

CUR 2.0 is complete and exact, and it is coarse. It has every dollar, at the grain of an hour, a usage type, a resource, and a principal. It never has a tenant you did not tag, or a request ([Chapter 10](10-attributing-bedrock-usage.md)).

Invocation logs are fine-grained and incomplete. They have every request's tokens with your `requestMetadata`. They have no prices, no discounts or credits, nothing for calls that bypass `bedrock-runtime`, and nothing for records that fail to arrive.

The *transaction cost ledger* joins the two. The bill decides **how much**. Telemetry decides **who**. Each trace's cost is its tokens multiplied by the effective rate the bill shows for those tokens, so the ledger sums to the bill by construction, and the gaps between the two sources become a number you manage instead of an error you hide.

## 12.2 The algorithm

**Cells.** Group both sources into cells that share every key the bill has:

| Key | From CUR 2.0 | From invocation logs |
|---|---|---|
| Time | `date_trunc(grain, line_item_usage_start_date)` | `date_trunc(grain, timestamp)` |
| Model | `line_item_resource_id`, text after the last `/` | `modelId`, text after the last `/` |
| Token kind | `line_item_usage_type`: input, output, cache read, cache write | `inputTokenCount`, `outputTokenCount`, cache fields |
| Feature, plan | `resourceTags/` then `iamPrincipal/` tags | `requestMetadata` |

The model key works because an inference profile's ARN in CUR ends with the ID the caller sent: `…:inference-profile/us.anthropic.claude-haiku-4-5-20251001-v1:0` and `…:application-inference-profile/k8x2examplep` meet the log's `modelId` after the last slash.

**Formulas.** For each cell *c*, with bill cost *C*, billed tokens *B* (usage amount times the pricing unit), and logged tokens *L*:

```
(12.1) effective rate            r_c = C_c / B_c
(12.2) token coverage            k_c = L_c / B_c
(12.3) direct cost of trace t    d_t,c = tokens_t,c × r_c
(12.4) residual                  R_c = C_c − L_c × r_c          (cost of billed tokens with no log)
(12.5) residual share of trace t s_t,c = R_c × tokens_t,c / L_c   if k_c ≥ threshold, else 0
(12.6) unattributed              U_c = C_c if L_c = 0; R_c if k_c < threshold; else 0
(12.7) invariant                 Σ_t (d + s) + Σ_c U_c = Σ_c C_c = Bedrock usage cost
```

Equation 12.1 makes the ledger honest about price. If the cell was billed at a discount, every trace in it gets the discounted rate. If the bill used a different rate than you expected, as with Regional and Global pricing ([Chapter 29](29-cross-region-inference-and-region-economics.md)), the ledger uses what you were actually charged.

Equation 12.5 is the policy decision. A well-covered cell has its residual spread over the traces that are in it: a 0.4 percent lost-log rate becomes a 0.4 percent uplift on each trace. A poorly covered cell keeps its residual unattributed, because spreading it would hide a broken pipeline.

## 12.3 The SQL

Six statements in [`ch12-cost-ledger/sql/`](../ch12-cost-ledger/sql/), one per file because Athena runs one statement per query:

| Query | Creates | Status |
|---|---|---|
| 12.0a `12-00a-invocation-logs-table.sql` | Athena table over S3 invocation logs with date partition projection | [UNTESTED] |
| 12.0b `12-00b-invocation-logs-view.sql` | Typed view `bedrock_invocations_v` (the offline tests create a table with the same columns) | [UNTESTED] |
| 12.1 `12-01-ledger-cells.sql` | View `ledger_cells`: the full outer join of bill cells and log cells, with *r* and *k* | [TESTED-OFFLINE] |
| 12.2 `12-02-cost-ledger.sql` | View `cost_ledger`: one row per trace and cell, plus unattributed rows | [TESTED-OFFLINE] |
| 12.3 `12-03-reconciliation.sql` | Ledger versus bill by model and feature | [TESTED-OFFLINE] |
| 12.4 `12-04-tenant-cpso.sql` | Model cost per successful outcome by tenant | [TESTED-OFFLINE] |

The core of Query 12.2:

```sql
CASE WHEN c.rate_per_token IS NULL THEN 0 ELSE t.tokens * c.rate_per_token END AS direct_cost,
CASE WHEN c.token_coverage >= ${min_coverage} AND c.log_tokens > 0
     THEN (c.bill_cost - c.log_tokens * c.rate_per_token) * t.tokens / c.log_tokens
     ELSE 0 END AS residual_cost
```

Three details matter in production:

- **Grain.** Use `${grain} = 'hour'` with an hourly CUR 2.0 export. Requests that start near the top of the hour can land in the neighbouring hour of the bill; the effect is a small coverage dip in both cells, not lost cost. The offline tests use `day` because the simulated bill is daily.
- **Units.** Query 12.1 converts `pricing_unit` values `1M tokens` and `1K tokens` to tokens. Run Query 5.1 on your own CUR to confirm the unit strings for every model you use, and extend the `CASE`.
- **Errors.** The view excludes log records with an `errorCode`. Throttled and failed requests are not billed for tokens.

Whatever the query cannot match falls to `unattributed` on purpose. Examples include Provisioned Throughput hours (token kind `other`, allocated in [Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md)), calls from principals that do not send `requestMetadata`, and Regions without invocation logging.

## 12.4 The field decision: a coverage threshold

The threshold in Equation 12.5 sets how much unexplained cost you are willing to spread. On CompanyASaaSProd's simulated November (scale 0.01, the 0.4 percent log-loss rate set in the generator; dollar figures multiplied by 100 to full volume) [SIMULATED OUTPUT]:

| `min_coverage` | Unattributed share | Residual spread over traces | Ledger total |
|---|---|---|---|
| 0 (spread everything) | 0.000% | USD 50 | USD 13,893 |
| 0.99 | 0.203% | USD 21 | USD 13,893 |
| 0.995 | 0.325% | USD 4 | USD 13,893 |
| 0.999 | 0.357% | USD 0 | USD 13,893 |

The total never changes; Equation 12.7 holds for every threshold, and the tests check it. Only the split between "spread" and "unattributed" moves.

**CompanyASaaSProd's decision:** `min_coverage = 0.99` per hourly cell, and an alarm if the monthly unattributed share exceeds 1 percent. The reasoning:

- Below 1 percent, the error a spread introduces into any tenant's cost is smaller than the month-to-month noise in that tenant's volume.
- A cell below 99 percent coverage almost always means a pipeline defect: a new service calling Bedrock without the gateway, logging disabled in a Region, a broken log delivery. Spreading would hide the defect.
- Tenant statements ([Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)) show unattributed cost as its own line, never folded into shared platform cost.

Pick your own threshold from your own log-loss rate: measure Query 12.3's `token_coverage` for a month of healthy operation, and set the threshold just below its 5th-percentile cell.

## 12.5 Worked example: the cost of one invoice

CompanyB' invoice `1-20261101-t-companyb-000018` failed validation once and succeeded on retry. It was called through CompanyB's application inference profile. The ledger has two rows for it [SIMULATED OUTPUT]:

```
trace_id                    token_kind  tokens  ledger_cost
1-20261101-t-companyb-000018 input      10,835  0.011919
1-20261101-t-companyb-000018 output      1,602  0.008811
```

The input rate is 0.011919 / 10,835 = USD 1.10 per million tokens and the output rate is USD 5.50 per million, exactly the Claude Haiku 4.5 Regional prices in the [Chapter 6](06-pricing-data-you-can-reproduce.md) snapshot, because the simulated bill carries no discounts. The invoice's model cost is USD 0.0207. A successful CompanyB invoice averages USD 0.0113 (most succeed on the first pass), so the retry nearly doubled this one's model cost. Across CompanyB's month, invoices that went to human review averaged USD 0.0224 in model cost *before* the reviewer's time, which is why [Chapter 3](03-ai-unit-economics.md)'s CPSO is dominated by quality, not price.

Reconciliation by model and feature (Query 12.3) [SIMULATED OUTPUT, ×100]:

```
model_key                                     feature     bill_cost  ledger_cost  minus_bill  coverage  residual_spread  unattributed_share
us.anthropic.claude-haiku-4-5-20251001-v1:0  extraction   6,982       6,982        0.00        0.9958    11               0.0026
k8x2examplep                                  extraction   6,859       6,859        0.00        0.9970    10               0.0015
us.amazon.nova-lite-v1:0                      assistant       52          52        0.00        0.9974     0               0.0026
```

Model cost per successful invoice by tenant (Query 12.4):

```
tenant_id   traces  successes  model_cost (×100)  model_cost_per_success
t-companyb   5,970      5,864             6,849               0.011680
t-longtail   2,970      2,903             3,445               0.011868
t-companyc   2,556      2,506             2,947               0.011762
t-companyd     495        484               571               0.011797
```

All four tenants are within 2 percent of each other, because they share one model and one token profile. The difference between tenants shows up when [Chapter 14](14-document-ingestion-and-processing.md) adds CompanyC's longer, 3.4-page invoices to the document-processing cost, and when [Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md) adds human review and the shared platform. The assistant's traces have no rows in the outcome table yet. Query 12.4 reports them as `traces_without_outcome`, which is the gap [Chapter 2](02-defining-successful-outcomes.md)'s outcome events for `policy_question_answered` close.

## 12.6 Lab 12.1: Build the ledger

**Status:** Queries 12.1 to 12.4 and [`ledger_offline.py`](../ch12-cost-ledger/ledger_offline.py) [TESTED-OFFLINE] on DuckDB (7 tests, including the bill invariant at four thresholds). Queries 12.0a and 12.0b, [`run_ledger_athena.sh`](../ch12-cost-ledger/run_ledger_athena.sh), and the Athena runs [UNTESTED].

### Prerequisites

- [Chapter 7](07-cur2-data-exports-athena.md) CUR 2.0 table (hourly, with resource IDs and caller identity data) in Athena.
- Lab 4.1 invocation logging delivering to S3, and at least one day of gateway traffic with `requestMetadata`.
- Outcome events ([Chapter 2](02-defining-successful-outcomes.md)) landed in a table named `outcomes` with `trace_id` and `status`. Lab 2.1 writes them as EMF; a CloudWatch Logs subscription or a daily export moves them to S3.

### Least-privilege permissions

[`ch12-cost-ledger/iam-policy-lab-12-1.json`](../ch12-cost-ledger/iam-policy-lab-12-1.json) extends the Lab 5.1 Athena reader policy with read access to the invocation-log prefix (`…/AWSLogs/ACCOUNT_ID/BedrockModelInvocationLogs/*`), Glue table management in a separate ledger database only, and `kms:Decrypt` through S3 if the log bucket uses SSE-KMS. Run it in the AI account, or replicate the logs to the account that holds the CUR table.

### Execution

Offline first:

```bash
cd ch12-cost-ledger
python3 -m pytest -q
python3 ledger_offline.py                    # prints Queries 12.3 and 12.4 on simulated data
python3 ledger_offline.py --min-coverage 0.999
```

On Athena, [`run_ledger_athena.sh`](../ch12-cost-ledger/run_ledger_athena.sh) creates the ledger database and runs the six statements in order, substituting only the named placeholders (it leaves the `${dt}` projection template for Athena):

```bash
CUR_TABLE=cur2.companyasaasprod_cur PERIOD=2026-11 LEDGER_DB=finops_ledger WORKGROUP=finops \
LOG_BUCKET=companyasaasprod-bedrock-logs-222233334444 LOG_PREFIX=invocations ACCOUNT_ID=222233334444 \
GRAIN=hour MIN_COVERAGE=0.99 ./run_ledger_athena.sh
```

Before the first run, list one day of your log prefix (`aws s3 ls --recursive`) and check that the key layout under `BedrockModelInvocationLogs/us-east-1/` matches the `yyyy/MM/dd` projection in Query 12.0a. Adjust the template if it does not.

### Expected output

Query 12.3 shows `ledger_minus_bill` of 0.00 for every row and a `token_coverage` near your log-loss rate. The offline run reproduces the tables in [Section 12.5](#125-worked-example-the-cost-of-one-invoice) [SIMULATED OUTPUT].

### Cost exposure

Athena at USD 5 per TB scanned [MEASURED price]. The JSON SerDe reads whole records, so record size drives cost. With text delivery on (the Lab 4.1 default), a CompanyASaaSProd extraction record carries the 6,000-token prompt and the completion, about 30 KB; a month of 1.5 million records is about 45 GB compressed-equivalent scanned, roughly USD 0.23 per full ledger build [ILLUSTRATIVE]. Without bodies a record is about 1 KB. A nightly job that rewrites only the metadata columns to Parquet cuts scans by about two orders of magnitude; [Chapter 15](15-storage-tiers-and-lifecycle.md) sets the retention schedule for the bodies.

### Cleanup

```sql
DROP VIEW IF EXISTS cost_ledger;
DROP VIEW IF EXISTS ledger_cells;
DROP VIEW IF EXISTS ${log_db}.bedrock_invocations_v;
DROP TABLE IF EXISTS ${log_db}.bedrock_invocation_logs;   -- external table; S3 data stays
```

## 12.7 Verification checklist

- [ ] The ledger total equals Bedrock usage cost from CUR for the month, to the cent.
- [ ] Monthly unattributed share is below your threshold (CompanyASaaSProd: 1 percent), and you can name the cause of each unattributed cell over USD 10.
- [ ] Token coverage per model is stable month to month; a step change opens an incident.
- [ ] Billed-token unit conversion covers every `pricing_unit` your Bedrock rows use.
- [ ] `requestMetadata` feature and plan agree with the caller's session tags. Compare `feature` with the session name in `principal_arn`; any disagreement sends cost to the wrong cell.
- [ ] Every extraction trace in the ledger has an outcome row; `traces_without_outcome` is zero for features that have outcome events.
- [ ] The ledger is rebuilt after CUR restatements (up to two weeks after month end, [Chapter 7](07-cur2-data-exports-athena.md)).
