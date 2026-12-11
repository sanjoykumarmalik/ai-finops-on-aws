# Appendix B. CUR 2.0 Column Reference for AI Workloads

The book's 59 SQL files use the 25 CUR 2.0 columns below. Meanings follow the AWS Data Exports CUR 2.0 table dictionary (retrieved 2026-12-10); the AI notes are this book's. "Needs" names the export table configuration that adds the column; columns without one are always present. The query lists are generated from the SQL files by [`appendices/build_appendices.py`](../appendices/build_appendices.py).

Athena reads map columns with `element_at(map, 'key')`, which returns NULL for a missing key; the subscript form `map['key']` fails on a missing key in Athena engine version 3. The DuckDB tests rewrite `element_at` with a literal key to the subscript form.

## Table B.1 Columns

| Column | Type | Needs | Meaning | For AI workloads | Used by queries |
|---|---|---|---|---|---|
| `billing_period` | string (partition) |  | Billing month of the row, written as YYYY-MM; the Athena table partition in this book's setup ([Chapter 7](07-cur2-data-exports-athena.md)). | Filter on it in every query; it is what keeps Athena scans, and cost, small. | 5.1, 5.2, 5.3, 5.4, 6.1, 07-00 (DDL), 7.1, 7.2, 7.3, 7.4, 9.1, 10.1, 12.1, 13.1, 13.2, 13.3, 19.1, 20.1, 22.1, 24.1, 28.1, 29.1, 29.2, 30.1, 31.1, 32.1, 33.1, 34.1, 35.1, 36.1, 37.1, 38.1, 39.1, 41.1, 43.1, 44.1, 45.1, 46.1, 52.1 |
| `line_item_usage_account_id` | string |  | Account ID of the account that used the service. | The first allocation key in CompanyASaaSProd's account structure ([Chapter 8](08-account-structure.md)). | 7.1, 9.1, 46.1, 48.1 |
| `line_item_line_item_type` | string |  | Kind of charge, such as Usage, Tax, Credit, Refund, Fee, SavingsPlanCoveredUsage, SavingsPlanNegation, SavingsPlanRecurringFee or DiscountedUsage. | Unit costs use Usage plus Savings Plan covered usage; credits and refunds are reported on their own line ([Chapter 5](05-how-aws-bills-ai.md)). | 5.1, 5.2, 6.1, 7.3, 7.4, 9.1, 10.1, 12.1, 13.3, 19.1, 20.1, 22.1, 24.1, 28.1, 29.1, 29.2, 30.1, 31.1, 32.1, 34.1, 36.1, 37.1, 38.1, 39.1, 41.1, 43.1, 44.1, 45.1, 46.1, 48.1, 55.1 |
| `line_item_usage_start_date` | timestamp |  | Start of the usage period the row covers; with hourly granularity, the hour. | Hourly rows are what make the cost ledger ([Chapter 12](12-joining-telemetry-to-the-bill.md)) and anomaly windows ([Chapter 55](55-the-cost-anomaly-runbook.md)) possible. | 7.1, 12.1, 13.2, 22.1, 35.1, 48.1, 55.1 |
| `line_item_product_code` | string |  | Code of the product billed, such as AmazonBedrock, AmazonBedrockService, AmazonBedrockFoundationModels or AmazonSageMaker. | Bedrock usage arrives under three product codes; filter on all three or on product_product_family ([Chapter 5](05-how-aws-bills-ai.md)). | 5.1, 5.2, 5.3, 5.4, 6.1, 7.3, 9.1, 13.2, 19.1, 20.1, 22.1, 31.1, 32.1, 34.1, 35.1, 36.1, 37.1, 38.1, 39.1, 41.1, 44.1, 45.1, 48.1, 55.1 |
| `product_servicecode` | string |  | Code of the service, from the price list. | Matches the service code in the Price List API, which the pricing snapshots use ([Chapter 6](06-pricing-data-you-can-reproduce.md)). | 5.1 |
| `product_product_family` | string |  | Product family from the price list; for Bedrock, Amazon Bedrock across the product codes. | The simplest single filter for all Bedrock usage. | 7.3, 7.4, 10.1, 12.1, 24.1, 28.1, 29.1, 29.2, 30.1 |
| `line_item_usage_type` | string |  | Usage type, with a Region prefix; for Bedrock it names the model, the token direction and the tier. | The column most of the book's queries parse for model and token kind (Chapters 7, 10, 12). | 5.1, 5.2, 5.3, 6.1, 12.1, 19.1, 20.1, 24.1, 28.1, 29.1, 29.2, 30.1, 31.1, 32.1, 34.1, 35.1, 36.1, 37.1, 38.1, 39.1, 41.1, 43.1, 44.1, 48.1, 55.1 |
| `line_item_operation` | string |  | Operation that produced the usage. | Separates, for example, batch from on-demand calls where the usage type does not. | 5.1 |
| `line_item_resource_id` | string | INCLUDE_RESOURCES | Identifier of the resource, where the service reports one. | For Bedrock, the inference profile or application inference profile ARN; for SageMaker, the endpoint or job ([Chapter 7](07-cur2-data-exports-athena.md)). | 5.3, 7.4, 9.1, 12.1, 13.2, 20.1, 29.2, 31.1, 32.1, 34.1, 55.1 |
| `line_item_iam_principal` | string | INCLUDE_IAM_PRINCIPAL_DATA | ARN of the IAM principal that made the request, for services that support caller attribution. | Data from 2026-04-08 onward; keeps assumed-role session names, unlike Cost Explorer ([Chapter 10](10-attributing-bedrock-usage.md)). | 5.4, 10.1, 52.1, 55.1 |
| `line_item_line_item_description` | string |  | Description of the line item, such as the rate applied. | Human-readable; never parse it when a structured column exists. | 5.2 |
| `line_item_usage_amount` | double |  | Quantity of usage in the row's pricing unit. | For Bedrock token usage types, tokens in the unit the price list uses; check pricing_unit before dividing. | 5.1, 5.2, 5.3, 6.1, 12.1, 19.1, 20.1, 24.1, 30.1, 31.1, 34.1, 35.1, 37.1, 43.1 |
| `pricing_unit` | string |  | Unit of line_item_usage_amount, such as tokens, hours or requests. | Normalize units before computing a rate ([Chapter 12](12-joining-telemetry-to-the-bill.md)). | 5.1, 6.1, 12.1, 37.1 |
| `line_item_unblended_cost` | double |  | Cost of the row at the rate charged, before discounts that appear as separate line items. | The book's default cost measure, matching what the bill shows. | 5.1, 5.2, 5.3, 5.4, 6.1, 7.1, 7.2, 7.3, 7.4, 9.1, 10.1, 12.1, 13.2, 13.3, 19.1, 20.1, 22.1, 24.1, 28.1, 29.1, 29.2, 30.1, 31.1, 32.1, 34.1, 37.1, 38.1, 39.1, 41.1, 43.1, 44.1, 45.1, 46.1, 55.1 |
| `pricing_public_on_demand_cost` | double |  | Cost of the usage at public on-demand rates. | Comparing it with line_item_unblended_cost shows commitment and discount effects ([Chapter 36](36-commitments-for-ai-compute.md)). | 6.1, 36.1, 48.1 |
| `tags` | map(string, string) |  | Tags on the row, with keys prefixed by source, such as resourceTags/, iamPrincipal/, accountTag/, costCategory/ or userAttribute/. | Read with element_at(tags, 'resourceTags/tenant') in Athena ([Chapter 9](09-tagging-strategy.md)). | 5.4, 7.2, 7.3, 9.1, 10.1, 12.1, 13.1, 19.1, 20.1, 22.1, 29.1, 33.1, 34.1, 38.1, 39.1, 41.1, 43.1, 44.1, 45.1, 52.1, 55.1 |
| `product` | map(string, string) |  | Product attributes not held in fixed columns. | For Bedrock, keys such as provider, model, inference_type and feature ([Chapter 7](07-cur2-data-exports-athena.md)). | 7.4, 24.1, 28.1 |
| `cost_category` | map(string, string) |  | Cost Category values for the row, keyed by Cost Category name. | CompanyASaaSProd's shared pools (Chapters 13 and 44). | 13.3 |
| `split_line_item_parent_resource_id` | string | INCLUDE_SPLIT_COST_ALLOCATION_DATA | Resource ID of the parent instance whose cost is split among containers. | Joins split rows back to the GPU node ([Chapter 13](13-cost-categories-and-split-cost-allocation.md)). | 13.1, 13.2, 13.3, 33.1 |
| `split_line_item_split_cost` | double | INCLUDE_SPLIT_COST_ALLOCATION_DATA | Share of the parent instance's cost allocated to the container or pod. | What a feature's pods pay for an EKS GPU node ([Chapter 13](13-cost-categories-and-split-cost-allocation.md)). | 13.1, 13.2, 33.1 |
| `split_line_item_unused_cost` | double | INCLUDE_SPLIT_COST_ALLOCATION_DATA | Share of the parent instance's unused cost attributed to the container or pod. | CompanyASaaSProd sends it to the platform as idle, not to features (Chapters 13 and 33). | 13.1, 13.2, 33.1, 44.1 |
| `savings_plan_savings_plan_a_r_n` | string |  | ARN of the Savings Plan that covered the usage. | Groups commitment coverage by plan ([Chapter 36](36-commitments-for-ai-compute.md)). | 36.1 |
| `savings_plan_used_commitment` | double |  | Amount of the plan's commitment used by the row. | Utilization is used over total commitment ([Chapter 36](36-commitments-for-ai-compute.md)). | 36.1 |
| `savings_plan_total_commitment_to_date` | double |  | Total commitment of the plan to date for the period. | The denominator of Savings Plan utilization. | 36.1 |

## Table B.2 Map keys

| Map | Key | Used by queries |
|---|---|---|
| `cost_category` | `companyasaasprod-cost-pool` | 13.3 |
| `product` | `feature` | 7.4 |
| `product` | `inference_type` | 7.4 |
| `product` | `model` | 7.4, 24.1, 28.1 |
| `product` | `provider` | 7.4 |
| `tags` | `costCategory/feature` | 9.1 |
| `tags` | `iamPrincipal/experiment` | 22.1 |
| `tags` | `iamPrincipal/feature` | 5.4, 7.3, 9.1, 10.1, 12.1, 22.1, 38.1, 39.1, 41.1, 43.1, 44.1 |
| `tags` | `iamPrincipal/plan` | 5.4, 10.1, 12.1, 29.1 |
| `tags` | `iamPrincipal/tenant` | 55.1 |
| `tags` | `resourceTags/aws:eks:namespace` | 13.1, 33.1 |
| `tags` | `resourceTags/experiment` | 22.1 |
| `tags` | `resourceTags/feature` | 7.3, 9.1, 10.1, 12.1, 22.1, 38.1, 39.1, 41.1, 43.1, 44.1 |
| `tags` | `resourceTags/model_version` | 19.1, 20.1 |
| `tags` | `resourceTags/plan` | 10.1, 12.1 |
| `tags` | `resourceTags/pool` | 44.1, 45.1 |
| `tags` | `resourceTags/tenant` | 5.4, 10.1, 55.1 |
| `tags` | `resourceTags/user:feature` | 34.1 |

## Table B.3 Table configurations the book turns on

| Configuration | Adds | Chapters |
|---|---|---|
| `INCLUDE_RESOURCES` | `line_item_resource_id` | 7, 10, 32, 55 |
| `INCLUDE_IAM_PRINCIPAL_DATA` | `line_item_iam_principal` (data from 2026-04-08) | 10, 47, 55 |
| `INCLUDE_SPLIT_COST_ALLOCATION_DATA` | `split_line_item_*` columns | 13, 33 |
| `TIME_GRANULARITY = HOURLY` | hourly `line_item_usage_start_date` | 7, 12, 55 |
