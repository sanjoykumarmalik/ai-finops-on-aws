# Chapter 7. CUR 2.0 with AWS Data Exports and Amazon Athena

> **Field decision.** Which CUR 2.0 export configuration gives us AI attribution at the grain we need, at a query cost we can afford to run every day?

## 7.1 Why CUR 2.0, and why now

Cost Explorer answers "how much" quickly. It cannot answer "how much did tenant `t-companyb`'s extraction traffic cost on the US geographic Claude profile between 14:00 and 15:00, by token type" — the question [Chapter 12](12-joining-telemetry-to-the-bill.md) needs. That requires the line-item data in the Cost and Usage Report, delivered by AWS Data Exports as **CUR 2.0**.

For AI workloads, CUR 2.0 has five features that matter, three of them recent enough that many organizations have not turned them on:

| Feature | How you get it | Why AI FinOps needs it |
|---|---|---|
| Hourly line items | Table configuration `TIME_GRANULARITY = HOURLY` | Joins to telemetry ([Chapter 12](12-joining-telemetry-to-the-bill.md)) and catches hour-scale anomalies ([Chapter 47](47-anomaly-detection.md)) |
| Resource IDs | `INCLUDE_RESOURCES = TRUE` | For Amazon Bedrock, `line_item_resource_id` carries the inference profile or application inference profile ARN; for SageMaker AI, the endpoint or job |
| Split cost allocation data | `INCLUDE_SPLIT_COST_ALLOCATION_DATA = TRUE` | Pod- and task-level cost on shared Amazon EKS and Amazon ECS clusters, including GPU, AWS Trainium and AWS Inferentia instances ([Chapter 13](13-cost-categories-and-split-cost-allocation.md)) |
| Caller identity | `INCLUDE_IAM_PRINCIPAL_DATA = TRUE` | Adds `line_item_iam_principal` and `iamPrincipal/` tags for Amazon Bedrock inference. Data is populated starting April 8, 2026 |
| Bedrock product attributes | Always present in the `product` map | Keys `provider`, `model`, `inference_type`, `feature` for Amazon Bedrock rows; `product_product_family = 'Amazon Bedrock'` for every Bedrock row, including AWS Marketplace models |

The table configuration names and the April 8, 2026 start date for IAM principal data are from the CUR 2.0 table dictionary (AWS Data Exports User Guide, retrieved 2026-12-10). Two more configurations exist and are covered elsewhere: `INCLUDE_CAPACITY_RESERVATION_DATA` ([Chapter 36](36-commitments-for-ai-compute.md)) and `INCLUDE_STANDARDIZED_COST_AND_RATE`, which adds 14 `cost_analytics_` columns comparing billed, list, contracted, effective, and public on-demand cost and rate ([Chapter 50](50-chargeback-and-pricing-ai-features.md)). **Table configurations cannot be changed after an export is created**; choose them now.

> **Update to Chapter 5.** The `product` map keys for Amazon Bedrock make model attribution simpler than parsing usage types. Query 7.4 uses them. Query 5.2 is still the way to get service tier, routing, and context band, which the documented map keys do not carry.

## 7.2 The cost of the export itself

CUR 2.0 has no charge for the export. You pay for S3 storage of the files and for Athena scans. Two settings multiply both:

- **Hourly granularity** produces up to 24 times as many rows as daily for usage that runs all day.
- **IAM principal data** multiplies Bedrock rows by the number of distinct calling identities. The AWS Billing user guide warns that it "will increase the number of CUR rows by a factor of the number of calling identities accessing each model." CompanyASaaSProd's caller role uses session names of the form `companyasaasprod-<feature>-<plan>`, so it produces 3 features × 3 plans = 9 identities, not one per request.

**Worked example 7.1 [ILLUSTRATIVE sizes, MEASURED Athena price].** CompanyASaaSProd's management account produces about 2.1 million CUR 2.0 rows a month with hourly granularity and resource IDs, of which about 140,000 are AI rows. As Parquet, that is roughly 180 MB per billing period. A Query 7.4 scan reads about 12 of the columns, around 40 MB. At USD 5.00 per TB scanned in `us-east-1` [MEASURED, AWS Price List, 2026-12-10], a daily run of the ten queries in this book's Part II costs:

```
10 queries × 40 MB × 30 days = 12 GB ≈ 0.0117 TB × 5.00 = USD 0.06 per month
```

The scan cost is negligible **if** queries filter on the `billing_period` partition and select only the columns they need. A single `SELECT *` over twelve months without a partition filter reads all 2.2 GB, which is still cheap for CompanyASaaSProd. For a large enterprise with a 50 GB monthly CUR, the same mistake costs USD 3 per query, and a dashboard that refreshes it every 15 minutes costs about USD 8,600 a month. Lab 7.1 enforces a per-query scan cap in the Athena workgroup for that reason.

## 7.3 Where to create the export

Create the export in the **management (payer) account** of your AWS Organization. Two reasons are specific to AI:

1. Caller identity data and IAM principal tag activation are managed from the management account. A member account cannot enable them for itself (AWS Cloud Financial Management Blog, "Track Amazon Bedrock Costs by Caller Identity," retrieved 2026-12-10).
2. A payer-level export sees all member accounts, which [Chapter 8](08-account-structure.md)'s account design relies on.

Data Exports is served from `us-east-1`. The bucket can be in any Region, but cross-Region reads from Athena add data transfer; keep the bucket and the Athena workgroup in the same Region.

## 7.4 Lab 7.1: Create an AI-ready CUR 2.0 export

**Status:** [`build_query_statement.py`](../ch07-cur2-athena/build_query_statement.py) [TESTED-OFFLINE] with botocore Stubber. [`cur2-export.yaml`](../ch07-cur2-athena/cur2-export.yaml) passes `cfn-lint` 1.62.0, which validates `AWS::BCMDataExports::Export` and `AWS::Athena::WorkGroup` against their resource schemas. Deployment [UNTESTED]. Queries 7.1 to 7.4 [TESTED-OFFLINE] on DuckDB with simulated CompanyASaaSProd data.

### Prerequisites

- Access to the management account, in `us-east-1`.
- Cost allocation tags you intend to use already decided ([Chapter 9](09-tagging-strategy.md)); activation can come later, but tags are not retroactive without a backfill.
- Python 3.11+, `boto3`, AWS CLI v2.

### Setup

```bash
cd ch07-cur2-athena
python3 -m pytest -q                 # 5 offline tests
```

### Least-privilege permissions

[`ch07-cur2-athena/iam-policy-lab-7-1-operator.json`](../ch07-cur2-athena/iam-policy-lab-7-1-operator.json) grants the Data Exports create, list and table actions on `*` and the export actions on the account's `export/*` ARNs, CloudFormation on two stack names, S3 on `companyasaasprod-cur2-*`, and Athena on the `finops` workgroup. The AWS-delivered `crawler-cfn.yml` template creates its own IAM role and AWS Glue resources; review it before you deploy it, or use the manual table path in step 4, which needs only Athena and Glue catalog permissions.

### Execution

```bash
# 1. Build a QueryStatement with every column valid for these table configurations
python3 build_query_statement.py --out query.sql \
  --prop TIME_GRANULARITY=HOURLY --prop INCLUDE_RESOURCES=TRUE \
  --prop INCLUDE_SPLIT_COST_ALLOCATION_DATA=TRUE --prop INCLUDE_IAM_PRINCIPAL_DATA=TRUE \
  --prop INCLUDE_MANUAL_DISCOUNT_COMPATIBILITY=FALSE

# 2. Create bucket, policy, export and Athena workgroup
aws cloudformation deploy --region us-east-1 --stack-name companyasaasprod-ch07 \
  --template-file cur2-export.yaml \
  --parameter-overrides "QueryStatement=$(cat query.sql)"

# 3. Wait for the first delivery (up to 24 hours), then check executions
EXPORT_ARN=$(aws cloudformation describe-stacks --stack-name companyasaasprod-ch07 --region us-east-1 \
  --query "Stacks[0].Outputs[?OutputKey=='ExportArn'].OutputValue" --output text)
aws bcm-data-exports list-executions --export-arn "$EXPORT_ARN" --region us-east-1

# 4a. Athena tables via the AWS-delivered template
BUCKET=$(aws cloudformation describe-stacks --stack-name companyasaasprod-ch07 --region us-east-1 \
  --query "Stacks[0].Outputs[?OutputKey=='CurBucketName'].OutputValue" --output text)
aws cloudformation deploy --region us-east-1 --stack-name companyasaasprod-ch07-crawler \
  --template-file <(aws s3 cp s3://$BUCKET/cur2/companyasaasprod-cur2-hourly/crawler-cfn.yml -) \
  --capabilities CAPABILITY_IAM
# 4b. ...or manually: run metadata/BILLING_PERIOD=YYYY-MM/<export>-create-table.sql in Athena,
#     then sql/07-00-partition-projection.sql so future months need no crawler.

# 5. Verify
export CUR_TABLE=<database>.<table> PERIOD=$(date -u +%Y-%m) WORKGROUP=finops
../ch05-aws-billing/run_athena_query.sh sql/07-01-partition-health.sql
../ch05-aws-billing/run_athena_query.sh sql/07-02-tag-keys-present.sql
../ch05-aws-billing/run_athena_query.sh sql/07-04-bedrock-by-product-attributes.sql
```

The S3 bucket policy in the template is the one the Data Exports user guide requires: `s3:PutObject` for `bcm-data-exports.amazonaws.com`, restricted by `aws:SourceArn` to exports in your account and by `aws:SourceAccount`. Data Exports cannot read or delete objects. The workgroup sets `BytesScannedCutoffPerQuery` to 10 GiB, so a runaway query fails instead of billing; at USD 5 per TB that cap is about USD 0.05 per query.

### Expected output [SIMULATED OUTPUT]

Query 7.1 (partition health):

```
billing_period  line_items  unblended_cost  first_usage_hour     last_usage_hour      accounts
2026-12           412,880       11,940.17   2026-12-01 00:00:00  2026-12-10 03:00:00         6
2026-11         2,104,512       33,602.44   2026-11-01 00:00:00  2026-11-30 23:00:00         6
```

`last_usage_hour` shows freshness. CUR 2.0 refreshes at least once a day, and AWS may update the previous billing period for up to two weeks after it ends (AWS Data Exports User Guide, "Understanding export delivery"). Treat a month as final for CPSO only after that window.

Query 7.4 (Bedrock by product attributes), for CompanyASaaSProd:

```
provider   model             inference_type  serving_mode  inference_profile_or_model_arn                                                  unblended_cost
Anthropic  Claude Haiku 4.5  input tokens    On-Demand     arn:aws:bedrock:us-east-1:222233334444:application-inference-profile/k8x2...      4,152.10
Anthropic  Claude Haiku 4.5  input tokens    On-Demand     arn:aws:bedrock:us-east-1:222233334444:inference-profile/us.anthropic.claude...   4,148.06
Anthropic  Claude Haiku 4.5  output tokens   On-Demand     arn:aws:bedrock:us-east-1:222233334444:application-inference-profile/k8x2...      2,760.45
Anthropic  Claude Haiku 4.5  output tokens   On-Demand     arn:aws:bedrock:us-east-1:222233334444:inference-profile/us.anthropic.claude...   2,757.15
Amazon     Nova Lite         output tokens   On-Demand     arn:aws:bedrock:us-east-1:222233334444:inference-profile/us.amazon.nova-lite...    214.31
```

Notice that the resource ID already separates CompanyB's application inference profile from everyone else's shared profile. [Chapter 10](10-attributing-bedrock-usage.md) builds on that.

### Cost exposure

- Data Exports: no charge for the export.
- S3: Standard storage for the CUR files (about 180 MB a month for CompanyASaaSProd; a few cents) and Athena results (expired after 30 days by the template's lifecycle rule).
- Athena: USD 5.00 per TB scanned, capped at 10 GiB per query by the workgroup.
- The crawler stack, if used, runs AWS Glue crawler jobs billed per DPU-hour; partition projection avoids them.

Worst case if forgotten: the export keeps delivering monthly (cents of S3 storage). That is usually what you want.

### Cleanup

```bash
aws cloudformation delete-stack --stack-name companyasaasprod-ch07-crawler --region us-east-1
aws s3 rm s3://$BUCKET --recursive        # only if you really want to discard the CUR history
aws cloudformation delete-stack --stack-name companyasaasprod-ch07 --region us-east-1
```

Deleting the export stops future deliveries. CUR history cannot be regenerated by a new export beyond what AWS backfills on request, so keep the bucket in production.

## 7.5 Four queries to run before trusting the table

1. **Partition health** (Query 7.1). Every month present, last hour recent, account count as expected.
2. **Tag keys present** (Query 7.2). Lists every key in the `tags` map with its cost. Keys carry a source prefix (`resourceTags/`, `iamPrincipal/`, `accountTag/`, `costCategory/`, `userAttribute/`). Write every later query against keys you have seen here, not keys you expect.
3. **AI tag coverage** (Query 7.3). The share of Bedrock and SageMaker AI cost carrying a `feature` key from either a resource tag or an IAM principal tag. CompanyASaaSProd's target is 95 percent; [Chapter 9](09-tagging-strategy.md) explains how to get there.
4. **Reconciliation.** Sum `line_item_unblended_cost` for the period by `line_item_line_item_type` and compare with the Bills page in the console. A difference larger than rounding means the table is incomplete or you are reading an unfinished period.

Two Athena dialect notes, because they cause most first-week errors:

- **Map access.** `tags['iamPrincipal/plan']` raises an error in Athena when the key is absent from a row. Use `element_at(tags, 'iamPrincipal/plan')`, which returns NULL. (DuckDB, used by this book's offline tests, behaves differently; the test helper [`common/sqltest.py`](../common/sqltest.py) translates.)
- **Partition filter.** Always filter `billing_period = 'YYYY-MM'`. Without it Athena reads every month.

## 7.6 Verification checklist

- [ ] One CUR 2.0 export in the management account, Parquet, hourly, with resource IDs, split cost allocation data, and caller identity data.
- [ ] The QueryStatement was generated from `GetTable`, and the table configurations used to generate it are stored next to it.
- [ ] Athena table created, with partition projection or a crawler for new billing periods.
- [ ] Athena workgroup enforces a per-query scan cap and publishes CloudWatch metrics.
- [ ] Query 7.1 shows every expected month and account; Query 7.2 lists the expected tag keys.
- [ ] Monthly totals reconcile to the Bills page by line item type.
- [ ] Every saved query filters on `billing_period` and uses `element_at` for map keys.
- [ ] CPSO for a month is marked final only after the two-week restatement window.
