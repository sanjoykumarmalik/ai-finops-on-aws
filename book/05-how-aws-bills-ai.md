# Chapter 5. How AWS Bills AI Workloads

> **Field decision.** Which line items belong to our AI workload, how do we recognize them in the Cost and Usage Report, and which ones are we missing?

## 5.1 There is no "AI" line on the bill

AWS bills AI work through dozens of services and thousands of usage types. Model inference on Amazon Bedrock alone spans 1,251 distinct usage types in `us-east-1` across three Price List offers [MEASURED, AWS Price List, 2026-12-10]. Add Amazon SageMaker AI, accelerated EC2 instances, storage, logging, retrieval, and networking, and the AI workload's cost is spread across most of the bill.

The FinOps task in this chapter is classification: build rules that assign each line item to a workload, a cost pool ([Chapter 4](04-the-running-workload-companyasaasprod.md)), and a pricing dimension, so that [Chapter 12](12-joining-telemetry-to-the-bill.md) can join them to telemetry. Get the rules wrong and every later number inherits the error.

## 5.2 Where AI cost appears

| Cost pool | Service | CUR 2.0 `line_item_product_code` | Typical usage-type shape (`us-east-1`) |
|---|---|---|---|
| Direct model | Amazon Bedrock, Amazon and some third-party models | `AmazonBedrock` | `USE1-NovaLite-input-tokens`, `USE1-NovaLite-output-tokens-batch` |
| Direct model | Amazon Bedrock, models billed through the newer service record | `AmazonBedrockService` | `USE1-Claude4.6Sonnet-input-tokens`, `USE1-anthropic.claude-haiku-4-5-mantle-input-tokens-standard` |
| Direct model | Amazon Bedrock, third-party models sold through AWS Marketplace | `AmazonBedrockFoundationModels` (Price List offer; verify the product code in your CUR with Query 5.1) | `USE1-MP:USE1_InputTokenCount-Units`, `USE1-MP:USE1_OutputTokenCount_Global-Units` |
| Direct compute | Amazon SageMaker AI | `AmazonSageMaker` | `USE1-Host:ml.g5.xlarge`, `USE1-Train:ml.g6.xlarge`, `USE1-Tsform:…`, `USE1-AsyncInf:…` |
| Direct compute | Amazon EC2 accelerated instances | `AmazonEC2` | `BoxUsage:p5.48xlarge`, `BoxUsage:g6.xlarge` (no Region prefix in `us-east-1`) |
| Direct compute | Amazon Bedrock AgentCore | `AmazonBedrockAgentCore` | Runtime, gateway, memory dimensions ([Chapter 41](41-the-cost-anatomy-of-agents.md)) |
| Data | Amazon Textract, Amazon S3, vector stores | `AmazonTextract`, `AmazonS3`, `AmazonES`, … | Pages, GB-months, OCU-hours |
| Shared platform | CloudWatch, X-Ray, ECS, ELB, NAT, VPC endpoints | various | Log ingestion, metrics, task-hours, data processed |

Three observations from this table shape the rest of the chapter.

**Bedrock has more than one product code.** Amazon Bedrock charges appear under at least three Price List offers: `AmazonBedrock`, `AmazonBedrockService`, and `AmazonBedrockFoundationModels`. AWS's own guidance for IAM principal analysis filters `product_servicecode IN ('AmazonBedrock', 'AmazonBedrockService')` (AWS Machine Learning Blog, "Tokenomics at scale," 2026-11-12). Third-party models sold through AWS Marketplace can carry different product codes and appear in Cost Explorer under their own service names (for example, a model name followed by "(Amazon Bedrock Edition)"). Never hard-code a single product code; run Query 5.1 in your own CUR and keep the list in version control.

**Marketplace usage types do not name the model.** `USE1-MP:USE1_InputTokenCount-Units` tells you it is input tokens in `us-east-1`, but not which model. For those rows, the model comes from the product code and the line-item description. Newer usage types under `AmazonBedrockService` embed the model name, for example `USE1-Claude4.6Sonnet-cache-read-input-token-count`.

**EC2 usage types in `us-east-1` have no Region prefix.** Most other Regions and services prefix usage types with a Region code (`USE1-`, `USW2-`, `EUC1-`). Classification rules must strip an optional prefix rather than assume one.

## 5.3 Anatomy of a Bedrock usage type

The Amazon Bedrock user guide ("Understanding your Amazon Bedrock Cost and Usage Report data," retrieved 2026-12-10) documents these patterns:

| Endpoint and tier | Pattern | Example |
|---|---|---|
| `bedrock-runtime`, Standard tier | `{region}-{model}-{token-type}` | `USE1-Claude4.6Sonnet-input-tokens` |
| `bedrock-runtime`, Priority or Flex | `{region}-{model}-{token-type}-{tier}` | `USE1-Nova2.0Lite-input-tokens-flex` |
| `bedrock-mantle` | `{region}-{model}-mantle-{token-type}-standard` | `USE1-openai.gpt-oss-120b-mantle-input-tokens-standard` |
| Global cross-Region inference | `{region}-{model}-{token-type}-cross-region-global` | `USE1-Claude4.6Sonnet-output-tokens-cross-region-global` |

And four token types: input, output, cache read, and cache write. The same page warns that summing only input and output tokens will not reconcile to the bill when prompt caching is in use, and that in-Region and cross-Region inference are priced differently.

The Price List adds dimensions that the user guide's table does not show. Running the Chapter 5 classifier against all 1,251 Bedrock usage types in the 2026-12-10 `us-east-1` snapshot surfaced these:

| Dimension | Values seen in usage types | Example |
|---|---|---|
| Token kind | input, output, cache read, cache write (including 1-hour and 30-minute cache writes) | `USE1-MP:USE1_cache_write_tokens_1h_standard-Units` |
| Service tier | standard, flex, priority, batch, reserved (TPM-hours), provisioned (model units), ultrafast | `USE1-MP:USE1_Reserved_3Month_InputTPM_Geo-Units` |
| Routing | in-Region or geographic, global | `USE1-MP:USE1_InputTokenCount_Global-Units` |
| Context band | standard, long context | `USE1-MP:USE1_input_tokens_long_ctx_standard-Units` |
| Non-token | guardrail text units, customization training and storage, custom model import, data automation pages, images and video, prompt routing, grounding, web search | `USE1-Guardrail-ContentPolicyUnitsConsumed` |

Spelling is inconsistent across offers (`input-tokens`, `InputTokenCount`, `input_tokens`, `MillionBatchInputTokens`), which is why Query 5.2 normalizes case and underscores before matching. After normalization, 5 of 1,251 usage types remained unclassified [TESTED-OFFLINE]: model storage, a search-unit dimension, a text-request count, a Cohere embedding dimension, and one Region code. New usage types appear every month. Review the `other` bucket monthly.

### Price differences that matter

From the 2026-12-10 snapshot [MEASURED], for Claude Haiku 4.5 in `us-east-1`, USD per 1M tokens:

| Dimension | Regional | Global |
|---|---|---|
| Input, standard | 1.10 | 1.00 |
| Output, standard | 5.50 | 5.00 |
| Input, batch | 0.55 | 0.50 |
| Output, batch | 2.75 | 2.50 |
| Cache read | 0.11 | 0.10 |
| Cache write (5-minute) | 1.375 | 1.25 |
| Cache write (1-hour) | 2.20 | 2.00 |

And for Amazon Nova 2 Lite, USD per 1K tokens: input 0.00033 (standard), 0.000165 (flex and batch), 0.0005775 (priority); output 0.00275, 0.001375, 0.0048125. Each tier is a fixed multiple of standard for that model: flex and batch at 50 percent, priority at 175 percent. Batch is half price for both. Global routing is about 9 percent cheaper than Regional for Claude Haiku 4.5. These ratios drive Chapters 24, 27, 28, and 29.

## 5.4 SageMaker AI and EC2

SageMaker AI usage types name the usage family and the instance type. The families relevant to this book:

| Usage family | Meaning | Price for `ml.g5.xlarge`, USD per hour [MEASURED] |
|---|---|---|
| `Host` | Real-time inference endpoint instance | 1.408 |
| `AsyncInf` | Asynchronous inference instance | 1.408 |
| `Tsform` | Batch transform instance | 1.408 |
| `Train` | Training job instance | 1.408 |

For `ml.g6.xlarge` the snapshot shows 1.1267 per hour for `Host`, `AsyncInf`, and `Tsform`, and 1.127 for `Train`. The family tells you *what kind of work* the instance-hour paid for; the resource ID (`line_item_resource_id`, available when the export includes resource IDs) tells you *which endpoint or job*. Neither tells you which tenant. [Chapter 32](32-multi-tenant-hosting-with-inference-components.md) handles that.

Accelerated EC2 instances (P, G, Inf, and Trn families) appear under `AmazonEC2` with `BoxUsage:` usage types for on-demand, and with separate line item types when covered by Savings Plans or reservations. Capacity Blocks for ML and On-Demand Capacity Reservations have their own usage types; [Chapter 36](36-commitments-for-ai-compute.md) covers them.

## 5.5 The surrounding bill

The model is often not the largest AI-attributable line. For CompanyASaaSProd, these appear every month and must be classified into the AI workload:

- **Amazon S3** for intake documents, invocation logs, training data, and vector indexes.
- **Amazon CloudWatch** for invocation logs (USD 0.50 per GB ingested, Standard class) and custom metrics (USD 0.30 per metric-month, first tier) [MEASURED, 2026-12-10].
- **Networking.** An AI gateway in private subnets that reaches Amazon Bedrock through a NAT gateway pays NAT data processing on every prompt and response. An interface VPC endpoint for `bedrock-runtime` replaces that with endpoint charges. [Chapter 44](44-allocating-shared-platform-costs.md) prices both for CompanyASaaSProd.
- **Data transfer** across Regions when cross-Region inference, replication, or multi-Region retrieval moves data.
- **The gateway and orchestration**: ECS tasks, load balancers, Step Functions transitions, Lambda.

## 5.6 Line item types and cost metrics

CUR 2.0 records each line item with a `line_item_line_item_type`. For AI unit economics, these matter most:

| Type | What it is | CPSO treatment |
|---|---|---|
| `Usage` | On-demand usage at public or negotiated rates | Include |
| `SavingsPlanCoveredUsage` | Usage covered by a Savings Plan (for example, Machine Learning Savings Plans for SageMaker AI) | Include at amortized cost |
| `SavingsPlanRecurringFee`, `SavingsPlanNegation` | Commitment fee and the negation of covered on-demand cost | Use amortized metrics instead of summing these by hand |
| `DiscountedUsage`, `RIFee` | Reserved capacity | Use amortized metrics |
| `Credit`, `Refund` | Promotional credits, refunds | **Exclude** from CPSO; report separately |
| `Tax` | Tax | Exclude from CPSO; include in cash forecast |

Use **amortized cost** for unit economics, so that a commitment purchased in one month does not make that month's CPSO spike and every later month look artificially cheap. Use **unblended or net unblended** for cash forecasting and invoice reconciliation. Exclude credits from CPSO: a credit program ends, and a CPSO that depended on it was never real.

## 5.7 Worked example: CompanyASaaSProd's November AI bill

CompanyASaaSProd ran Queries 5.1 to 5.3 against its November CUR 2.0 table and classified the AI account's spend. The amounts are **[ILLUSTRATIVE]**, built from the [Chapter 3](03-ai-unit-economics.md) calculator and the [Chapter 4](04-the-running-workload-companyasaasprod.md) volumes with measured unit prices where shown.

| Line | Usage type (abbreviated) | Basis | Amount, USD |
|---|---|---|---|
| Extraction, Claude Haiku 4.5, input | `MP:…InputTokenCount-Units` | 7.546 B tokens (incl. retries) × 1.10 per 1M [price MEASURED] | 8,300 |
| Extraction, Claude Haiku 4.5, output | `MP:…OutputTokenCount-Units` | 1.003 B tokens (incl. retries) × 5.50 per 1M | 5,518 |
| OCR | Textract | placeholder 0.010 per invoice (verified in [Chapter 14](14-document-ingestion-and-processing.md)) | 12,000 |
| GL classifier | `Host:ml.g6.xlarge` | 2 instances × 730 h × 1.1267 [price MEASURED] | 1,645 |
| Policy assistant | Nova Lite tokens, embeddings, vector store | [Chapter 38](38-the-cost-anatomy-of-rag.md) | 1,080 |
| Exception agent | AgentCore runtime, model tokens | [Chapter 41](41-the-cost-anatomy-of-agents.md) | 3,240 |
| Invocation logs | CloudWatch `DataProcessing-Bytes`, `TimedStorage-ByteHrs`; S3 | ~8.4 GB ingested | 41 |
| Gateway | ECS, ELB, VPC endpoints | [Chapter 44](44-allocating-shared-platform-costs.md) | 620 |
| **Total AI account** | | | **32,444** |

Two corrections came out of the classification. First, Cost Explorer's service view ([Chapter 1](01-the-one-decision.md)) had missed USD 12,000 of Textract because the first-pass heuristic searched only for "Bedrock" and "SageMaker". Second, the AI gateway's VPC endpoint and load balancer charges sat in the shared networking account and had been allocated to "infrastructure"; they belong to the AI workload's shared-platform pool.

## 5.8 Lab 5.1: Classify AI line items in CUR 2.0

**Status:** All four queries [TESTED-OFFLINE] on DuckDB 1.x with synthetic CUR rows built from real Price List usage types ([`ch05-aws-billing/test_sql.py`](../ch05-aws-billing/test_sql.py)); the only dialect translation is `element_at(map, key)` to `map[key]`. Athena execution [UNTESTED].

### Prerequisites

- **Option A (offline):** Python 3.11+, `duckdb`, `pytest`. No AWS account needed.
- **Option B (Athena):** a CUR 2.0 export delivered as Parquet with the Athena integration ([Chapter 7](07-cur2-data-exports-athena.md) creates one), an Athena workgroup with a results location, and at least one complete billing period. Query 5.4 also needs the caller identity option and activated tags.

### Setup

```bash
cd ch05-aws-billing
pip install duckdb pytest pandas
python3 -m pytest -q                       # Option A: 4 tests
```

### Least-privilege permissions (Option B)

[`ch05-aws-billing/iam-policy-lab-5-1-athena-reader.json`](../ch05-aws-billing/iam-policy-lab-5-1-athena-reader.json) grants Athena query actions on one workgroup, Glue catalog read on the CUR database, S3 read on the CUR prefix, and S3 write on the results prefix. Replace `ACCOUNT_ID`, `WORKGROUP_NAME`, `CUR_DATABASE`, `CUR_BUCKET`, `CUR_PREFIX`, and `RESULTS_BUCKET`. If the CUR bucket uses SSE-KMS, add `kms:Decrypt` on that key.

### Execution (Option B)

```bash
export CUR_TABLE=cur_database.cur2_table PERIOD=2026-11 WORKGROUP=finops
./run_athena_query.sh sql/05-01-discover-ai-line-items.sql
./run_athena_query.sh sql/05-02-bedrock-by-model-token-tier.sql
./run_athena_query.sh sql/05-03-sagemaker-by-usage-family.sql
./run_athena_query.sh sql/05-04-iam-principal-and-tags.sql   # needs caller identity data
```

Query 5.2 in full ([`ch05-aws-billing/sql/05-02-bedrock-by-model-token-tier.sql`](../ch05-aws-billing/sql/05-02-bedrock-by-model-token-tier.sql)), abbreviated here to its classification logic:

```sql
WITH b AS (
  SELECT line_item_product_code, line_item_usage_type, line_item_usage_amount, line_item_unblended_cost,
         regexp_replace(line_item_usage_type, '^[A-Z]{3,4}[0-9]-', '') AS ut,
         replace(lower(regexp_replace(line_item_usage_type, '^[A-Z]{3,4}[0-9]-', '')), '_', '-') AS n
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_product_code IN ('AmazonBedrock', 'AmazonBedrockService', 'AmazonBedrockFoundationModels')
    AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
)
SELECT line_item_product_code,
       CASE WHEN ut LIKE 'MP:%' THEN '(marketplace: see product code/description)'
            ELSE regexp_extract(ut, '^(.*?)-(mantle-)?(input|output|cache|Customization|Guardrail|RFT)', 1)
       END AS model_hint,
       CASE WHEN n LIKE '%cache-read%'  OR n LIKE '%cacheread%'  THEN 'cache_read'
            WHEN n LIKE '%cache-write%' OR n LIKE '%cachewrite%' THEN 'cache_write'
            WHEN n LIKE '%reserved%' AND n LIKE '%tpm%'          THEN 'reserved_tpm_hours'
            WHEN n LIKE '%provisionedthroughput%' OR n LIKE '%modelunits%' THEN 'provisioned_model_units'
            WHEN n LIKE '%input-token%'  OR n LIKE '%inputtokencount%'  OR n LIKE '%batchinputtokens%'  THEN 'input'
            WHEN n LIKE '%output-token%' OR n LIKE '%outputtokencount%' OR n LIKE '%batchoutputtokens%' THEN 'output'
            -- ... custom model import, guardrail, data automation, feature requests, customization, media
            ELSE 'other' END AS token_kind,
       CASE WHEN n LIKE '%batch%' THEN 'batch' WHEN n LIKE '%flex%' THEN 'flex'
            WHEN n LIKE '%priority%' THEN 'priority' WHEN n LIKE '%ultrafast%' THEN 'ultrafast'
            WHEN n LIKE '%reserved%' THEN 'reserved'
            WHEN n LIKE '%provisioned%' OR n LIKE '%modelunits%' THEN 'provisioned'
            ELSE 'standard' END AS tier,
       CASE WHEN n LIKE '%global%' THEN 'global' ELSE 'regional_or_geo' END AS routing,
       CASE WHEN n LIKE '%long-ctx%' OR n LIKE '%long-context%' THEN 'long' ELSE 'standard' END AS context_band,
       SUM(line_item_usage_amount) AS usage_amount,
       ROUND(SUM(line_item_unblended_cost), 4) AS unblended_cost
FROM b GROUP BY 1, 2, 3, 4, 5, 6 ORDER BY unblended_cost DESC;
```

`usage_amount` is in the row's `pricing_unit`, which differs across offers (1K tokens, 1M tokens, units). Do not add usage amounts across rows with different pricing units.

### Expected output [SIMULATED OUTPUT]

Query 5.2 for CompanyASaaSProd, November:

```
line_item_product_code         model_hint                                   token_kind  tier      routing          context_band  unblended_cost
AmazonBedrockFoundationModels  (marketplace: see product code/description)  input       standard  regional_or_geo  standard      8300.1600
AmazonBedrockFoundationModels  (marketplace: see product code/description)  output      standard  regional_or_geo  standard      5517.6000
AmazonBedrock                  NovaLite                                     output      standard  regional_or_geo  standard       214.3100
AmazonBedrock                  NovaLite                                     input       standard  regional_or_geo  standard       121.5000
AmazonBedrock                  TitanEmbeddingV2-Text                        input       standard  regional_or_geo  standard         3.9000
```

Athena reports `DataScannedInBytes` for each query. On a Parquet CUR 2.0 table filtered to one billing period, scans of tens to hundreds of megabytes are typical for these column selections.

### Cost exposure

Option A: none. Option B: Athena at USD 5.00 per TB scanned in `us-east-1` [MEASURED, AWS Price List offer `AmazonAthena`, usage type `USE1-DataScannedInTB`, 2026-12-10]. A 500 MB scan costs USD 0.0025. Athena query results stored in S3 accrue standard storage charges until deleted.

### Cleanup

Delete query results from the results prefix (`aws s3 rm s3://RESULTS_BUCKET/athena-results/ --recursive`) or set a lifecycle rule on it. No other resources are created.

## 5.9 Verification checklist

- [ ] The list of AI-related product codes comes from Query 5.1 on your own CUR, not from this book.
- [ ] Classification rules strip an optional Region prefix and normalize case and underscores.
- [ ] Cache read and cache write tokens are classified separately from input tokens.
- [ ] Service tier (standard, flex, priority, batch, reserved, provisioned) and routing (regional or geographic versus global) are separate columns.
- [ ] Marketplace rows are attributed to a model using product code and description.
- [ ] The `other` bucket is reviewed monthly and has an owner.
- [ ] CPSO uses amortized cost and excludes credits, refunds, and tax.
- [ ] Surrounding costs (S3, CloudWatch, networking, gateway, Textract) are classified into the AI workload's pools.
