# Chapter 6. Pricing Data You Can Reproduce

> **Field decision.** Where do the prices in our estimates come from, how do we prove which version we used, and how do we find out when they change?

## 6.1 The problem with prices in slides

Every AI business case contains a price. Most cannot say where it came from. Someone copied it from a pricing page in March, the page changed in June, a new service tier appeared in November, and by the time the CFO asks why the forecast is 30 percent off, nobody can reconstruct the original estimate.

AI prices change faster than most cloud prices. New models launch with new price points, older models are repriced, new tiers (Flex, Priority, reserved capacity) and routing options (geographic and global cross-Region inference) add dimensions, and caching adds token types. A FinOps practice for AI needs prices that are:

1. **Sourced** from an AWS system, not transcribed by hand.
2. **Versioned**, with the Price List version and publication date recorded.
3. **Scoped** to a Region, currency, and service tier.
4. **Diff-able**, so that a change is a reviewable event.
5. **Adjusted** to your effective rate when you have discounts or commitments.

This chapter builds that discipline with the AWS Price List and the companion repository. Every calculator in this book reads prices from the snapshot this chapter produces.

## 6.2 The AWS Price List: two interfaces

AWS publishes prices through the AWS Price List, which has two programmatic interfaces.

**The Bulk API** serves complete offer files as JSON or CSV over plain HTTPS. It needs no AWS credentials. The entry point is a single index:

```
https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json
```

The index lists every offer (service) and points to a Region index for each. Each Region index points to a **versioned** file whose URL contains the version timestamp:

```
https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261204184017/us-east-1/index.json
```

That URL is the citation. It will return the same content tomorrow, which is what makes an estimate reproducible.

**The Query API** (`aws pricing …`) lets you filter products by attribute without downloading whole files: `DescribeServices`, `GetAttributeValues`, `GetProducts`, and, for versioned files, `ListPriceLists` and `GetPriceListFileUrl`. It requires IAM permissions (`pricing:*` read actions) and is subject to API quotas. The AWS Billing user guide recommends the Bulk API when the Query API's throughput or quota is insufficient.

| Need | Use |
|---|---|
| Snapshot dozens of prices for a calculator, reproducibly | Bulk API, versioned URLs |
| Look up one price interactively | Query API `get-products` |
| Get the versioned file for a Region and date | Query API `list-price-lists` + `get-price-list-file-url` |
| Be told when prices change | Amazon SNS price-update topics ([Section 6.5](#65-lab-62-detect-price-changes)) |

### What the Price List looked like on 2026-12-10 [MEASURED]

| Item | Value |
|---|---|
| Index publication date | `2026-12-10T02:11:06Z` |
| `AmazonBedrock` `us-east-1` version | `20261204184017` |
| `AmazonBedrockFoundationModels` `us-east-1` version | `20261208131252` |
| `AmazonBedrockService` `us-east-1` version | `20261209044224` |
| `AmazonSageMaker` `us-east-1` version | `20261209015736` |
| `AmazonAthena` `us-east-1` version | `20261201160306` |
| `AmazonCloudWatch` `us-east-1` version | `20261208053522` |
| Distinct Bedrock usage types in `us-east-1` across the three Bedrock offers | 1,251 |

Each offer is versioned independently. Record every version you use, not just the index date.

## 6.3 Pitfalls when reading AI prices

**Units differ by offer.** Amazon models in `AmazonBedrock` are priced per **1K tokens**; third-party models in `AmazonBedrockFoundationModels` per **1M tokens**. Claude Haiku 4.5 input is `1.10` per `1M tokens`; Amazon Nova Lite input is `0.00006` per `1K tokens`, which is 0.06 per 1M. Normalize before comparing ([`common/pricing_lookup.py`](../common/pricing_lookup.py)).

**One model, many prices.** Claude Haiku 4.5 in `us-east-1` has 14 on-demand token price rows in the snapshot: input, output, cache read, and cache write (5-minute and 1-hour), each in Regional and Global variants, plus batch. Choosing the wrong row is a 9 to 100 percent error.

**Labels in the Price List are not always the labels in the console.** The Price List distinguishes "Regional" and "Global" rows for Anthropic models. The Bedrock console and model cards speak of geographic (for example, `us.`) and global inference profiles. This book maps the `us.` geographic profile to the Regional rows and the `global.` profile to the Global rows, and [Chapter 29](29-cross-region-inference-and-region-economics.md) verifies that mapping against CUR line items. Verify it in your own CUR before relying on it.

**Tiered prices need ranges.** CloudWatch custom metrics are tiered (0.30, 0.10, 0.05, 0.02 USD per metric-month at 0, 10,000, 250,000, and 1,000,000 metrics). The snapshot keeps `begin_range` so tiered calculations are correct.

**Public price is not your price.** Private pricing agreements, Savings Plans, reservations, and credits change what you pay. [Section 6.6](#66-from-public-price-to-your-price) shows how to measure your effective rate from CUR 2.0.

## 6.4 Lab 6.1: Snapshot the prices this book uses

**Status:** [TESTED-OFFLINE]. Run by the author on 2026-12-10 against the live public Bulk API with no AWS credentials. The output is committed at [`common/pricing/prices-us-east-1-2026-12-10.json`](../common/pricing/prices-us-east-1-2026-12-10.json).

### Prerequisites

Python 3.11+. Outbound HTTPS to `pricing.us-east-1.amazonaws.com`. No AWS account.

### Setup

```bash
cd ai-finops-on-aws
python3 -m pytest -q ch06-pricing-data      # 4 tests: provenance, known prices, diff logic
```

### Least-privilege permissions

None. The Bulk API is public.

### Execution

```bash
python3 ch06-pricing-data/snapshot_prices.py --region us-east-1 \
  --out common/pricing/prices-us-east-1-$(date -u +%F).json
```

[`snapshot_prices.py`](../ch06-pricing-data/snapshot_prices.py) keeps only usage types that match its `WATCHLIST` regular expressions, so the output is small enough to review in a pull request. Add patterns as you adopt new models or services.

### Expected output [MEASURED, 2026-12-10]

```
AmazonBedrock: 24 rows from /offers/v1.0/aws/AmazonBedrock/20261204184017/us-east-1/index.json
AmazonBedrockFoundationModels: 24 rows from /offers/v1.0/aws/AmazonBedrockFoundationModels/20261208131252/us-east-1/index.json
AmazonSageMaker: 16 rows from /offers/v1.0/aws/AmazonSageMaker/20261209015736/us-east-1/index.json
AmazonAthena: 1 rows from /offers/v1.0/aws/AmazonAthena/20261201160306/us-east-1/index.json
AmazonCloudWatch: 2 rows from /offers/v1.0/aws/AmazonCloudWatch/20261208053522/us-east-1/index.json
wrote common/pricing/prices-us-east-1-2026-12-10.json
```

A row of the snapshot:

```json
{
  "model_or_service": "Claude Haiku 4.5",
  "usagetype": "USE1-MP:USE1_InputTokenCount-Units",
  "unit": "1M tokens",
  "usd_per_unit": 1.1,
  "begin_range": "0",
  "description": "AWS Marketplace software usage|us-east-1|Million Input Tokens Regional"
}
```

### Cost exposure

None. The script downloads about 8 MB from a public endpoint.

### Cleanup

None.

## 6.5 Lab 6.2: Detect price changes

**Status:** [`diff_snapshots.py`](../ch06-pricing-data/diff_snapshots.py) [TESTED-OFFLINE]. The SNS subscription template passes `cfn-lint` 1.62.0; deployment [UNTESTED].

A price change should be an event that someone reviews, not something discovered in next month's variance report.

### Prerequisites

Two snapshots. For the notification part: an AWS account and permission to create an SQS queue and an SNS subscription in `us-east-1`.

### Execution, offline diff

```bash
python3 ch06-pricing-data/diff_snapshots.py \
  common/pricing/prices-us-east-1-2026-12-10.json \
  common/pricing/prices-us-east-1-2027-01-10.json
echo "exit code $?"        # 0 = unchanged, 3 = changed
```

**Expected output [SIMULATED OUTPUT]** if a price were cut by 20 percent:

```
old: 2026-12-10T02:11:06Z  new: 2027-01-10T01:58:40Z  region: us-east-1
CHANGED  AmazonBedrock Nova Lite USE1-NovaLite-input-tokens: 6e-05 -> 4.8e-05 1K tokens (-20.0%)
exit code 3
```

Run the diff in CI. A non-zero exit opens a review: rerun the CPSO calculators ([Chapter 3](03-ai-unit-economics.md)), update forecasts ([Chapter 46](46-forecasting-ai-spend.md)), and check whether a cheaper tier or model now changes a routing decision ([Chapter 25](25-model-selection-and-routing.md)).

### Execution, notifications

AWS publishes price-update notifications to Amazon SNS topics in `us-east-1` ("Setting up price update notifications," AWS Billing User Guide, retrieved 2026-12-10):

| Topic | ARN |
|---|---|
| Every price change | `arn:aws:sns:us-east-1:278350005181:price-list-api` |
| Daily aggregated changes | `arn:aws:sns:us-east-1:278350005181:daily-aggregated-price-list-api` |
| Savings Plans | `arn:aws:sns:us-east-1:626627529009:SavingsPlanPublishNotifications` |

[`ch06-pricing-data/price-change-subscription.yaml`](../ch06-pricing-data/price-change-subscription.yaml) subscribes an encrypted SQS queue to the daily aggregated topic. Messages contain the `offerCode`, the new `version`, and URLs of the new offer files, which is exactly what [`snapshot_prices.py`](../ch06-pricing-data/snapshot_prices.py) needs.

```bash
aws cloudformation deploy --region us-east-1 --stack-name companyasaasprod-ch06 \
  --template-file ch06-pricing-data/price-change-subscription.yaml
QURL=$(aws cloudformation describe-stacks --stack-name companyasaasprod-ch06 --region us-east-1 \
  --query "Stacks[0].Outputs[0].OutputValue" --output text)
aws sqs receive-message --queue-url "$QURL" --max-number-of-messages 10 --region us-east-1 \
  --query 'Messages[].Body' --output text | python3 -c \
  'import sys,json; [print(json.loads(l)["offerCode"], json.loads(l)["version"]) for l in sys.stdin if l.strip()]'
```

**Expected output [SIMULATED OUTPUT]**, after a day:

```
AmazonBedrock 20261211093012
AmazonEC2 20261211120455
...
```

Filter for the offer codes you care about. The daily topic covers every AWS service, so most messages are irrelevant to an AI workload.

**Least-privilege permissions:** `sqs:CreateQueue`, `sqs:DeleteQueue`, `sqs:SetQueueAttributes`, `sqs:GetQueueAttributes`, `sqs:TagQueue`, `sqs:ReceiveMessage`, `sqs:DeleteMessage` on `arn:aws:sqs:us-east-1:ACCOUNT_ID:companyasaasprod-price-list-changes`; `sns:Subscribe` and `sns:Unsubscribe` on the topic ARN; CloudFormation stack actions on `companyasaasprod-ch06`.

**Cost exposure:** SQS requests for a few messages a day are negligible (a few hundred requests a month). Unread messages expire after 14 days. Worst case if forgotten: cents per month.

**Cleanup:**

```bash
aws cloudformation delete-stack --stack-name companyasaasprod-ch06 --region us-east-1
```

## 6.6 From public price to your price

The Price List gives public on-demand rates. CUR 2.0 gives both the public rate and what you were charged. Query 6.1 ([`ch06-pricing-data/sql/06-01-effective-vs-public-rate.sql`](../ch06-pricing-data/sql/06-01-effective-vs-public-rate.sql)) computes the effective discount by usage type:

```sql
SELECT line_item_product_code, line_item_usage_type, pricing_unit,
       SUM(line_item_usage_amount)                  AS usage_amount,
       ROUND(SUM(pricing_public_on_demand_cost), 4) AS public_on_demand_cost,
       ROUND(SUM(line_item_unblended_cost), 4)      AS unblended_cost,
       ROUND(1 - SUM(line_item_unblended_cost)
                 / NULLIF(SUM(pricing_public_on_demand_cost), 0), 4) AS effective_discount
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_line_item_type = 'Usage'
  AND line_item_product_code IN ('AmazonBedrock', 'AmazonBedrockService',
                                 'AmazonBedrockFoundationModels', 'AmazonSageMaker')
GROUP BY 1, 2, 3
HAVING SUM(pricing_public_on_demand_cost) > 0
ORDER BY public_on_demand_cost DESC;
```

**Expected output [SIMULATED OUTPUT]** (DuckDB, synthetic rows):

```
line_item_product_code  line_item_usage_type         pricing_unit  usage_amount  public_on_demand_cost  unblended_cost  effective_discount
AmazonSageMaker         USE1-Host:ml.g6.xlarge       Hrs                 1460.0                1644.98         1644.98                 0.0
AmazonBedrock           USE1-NovaLite-input-tokens   1K tokens        2025000.0                 121.50          109.35                 0.1
```

If you have negotiated discounts that apply after unblending, repeat with `line_item_net_unblended_cost`. For commitment-covered usage (`SavingsPlanCoveredUsage`, `DiscountedUsage`), use the amortized cost columns described in Chapter 36.

Feed the measured `effective_discount` into the calculators as a multiplier on public prices, per usage type. Keep the public snapshot as the base so that a change in either the public price or your discount is visible separately.

## 6.7 Lab 6.3: Query one price with the Price List Query API

**Status:** [UNTESTED]. Commands follow the AWS Billing User Guide and the `pricing` CLI reference.

**Prerequisites:** AWS CLI v2; credentials with the policy below.

**Least-privilege permissions:** [`ch06-pricing-data/iam-policy-lab-6-3.json`](../ch06-pricing-data/iam-policy-lab-6-3.json):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "PriceListReadOnly",
    "Effect": "Allow",
    "Action": ["pricing:DescribeServices", "pricing:GetAttributeValues", "pricing:GetProducts",
               "pricing:ListPriceLists", "pricing:GetPriceListFileUrl"],
    "Resource": "*"
  }]
}
```

**Execution:** [`ch06-pricing-data/query_api_examples.sh`](../ch06-pricing-data/query_api_examples.sh), whose central call is:

```bash
aws pricing get-products --service-code AmazonBedrock --region us-east-1 \
  --filters Type=TERM_MATCH,Field=usagetype,Value=USE1-NovaLite-input-tokens
```

**Expected output [SIMULATED OUTPUT]** of the script's step 2:

```
USE1-NovaLite-input-tokens 1K tokens 0.0000600000 2026-12-04T18:40:17Z
```

The same value as the Bulk API snapshot. If the two disagree, the Query API is returning a newer version; rerun Lab 6.1.

**Cost exposure:** the Price List Query API has no per-request charge listed on the AWS Billing pages at the time of writing; it is subject to API quotas. No resources are created.

**Cleanup:** none.

## 6.8 Verification checklist

- [ ] Every price in every estimate comes from a committed snapshot file.
- [ ] Each snapshot records the Region, index publication date, and per-offer version URL.
- [ ] Units are normalized (1K tokens versus 1M tokens) in code, not by hand.
- [ ] The service tier, routing, and token kind of each price row are explicit.
- [ ] A price-change diff runs on a schedule or on SNS notification, and changes trigger a review.
- [ ] Effective discount by usage type is measured from CUR 2.0 and applied as a separate multiplier.
- [ ] Credits are excluded from effective-rate calculations.
