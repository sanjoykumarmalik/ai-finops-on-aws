# Chapter 24. Bedrock Pricing Modes and Service Tiers

> **Field decision.** Which tier fits each request class?

## 24.1 Seven ways to buy the same token

Amazon Bedrock sells the same model output in up to seven ways. They differ in price, latency, assurance and commitment. In us-east-1 (Price List, AmazonBedrock offer 20261204184017 and AmazonBedrockFoundationModels offer 20261208131252, 2026-12-10) [MEASURED]:

| Mode | How you select it | Price relative to Standard | What you trade |
|---|---|---|---|
| **Standard** (on-demand) | Default, or `serviceTier={"type":"default"}` | 1.00× | Nothing; shares the on-demand quota |
| **Global cross-Region** | `global.` inference profile | 0.91× (about 10% below geographic) | Requests may be processed in any supported commercial Region ([Chapter 29](29-cross-region-inference-and-region-economics.md)) |
| **Flex** | `serviceTier={"type":"flex"}` | 0.50× | Longer processing times; shares the on-demand quota |
| **Priority** | `serviceTier={"type":"priority"}` | 1.75× | Nothing; requests are served ahead of Standard and Flex |
| **Batch** | `CreateModelInvocationJob` | 0.50× | Asynchronous: results in hours, minimum job sizes ([Chapter 28](28-batch-inference.md)) |
| **Reserved** | Agreed with your AWS account team; `serviceTier={"type":"reserved"}` | Fixed fee per 1K tokens-per-minute per hour, 1- or 3-month term | Pay for capacity whether you use it or not; 99.5% uptime target; overflow goes to Standard |
| **Provisioned Throughput** | `CreateProvisionedModelThroughput` | Fixed fee per model unit per hour (no commitment, 1 month, 6 months) | Throughput per model unit is not published |

The Bedrock pricing page states the Flex discount (50 percent) and the Priority premium (75 percent). The Price List rows for Nova 2 Lite confirm them exactly: USD 0.33 per million input tokens Standard, USD 0.165 Flex and USD 0.5775 Priority.

Not every model offers every mode. In the 2026-12-10 snapshot:

- **Claude Haiku 4.5** has Standard (geographic and global), Batch and Reserved rows. It has no Flex or Priority rows.
- **Nova Lite and Nova Micro** have Standard, Batch and Provisioned Throughput.
- **Nova 2 Lite and Nova 2 Pro** have all four on-demand tiers.
- **Claude Haiku 5.5** has only Standard ([Chapter 25](25-model-selection-and-routing.md)).

Check the model card before you design around a tier. The tier you can choose is decided by the model, not by your workload.

The tier is set per request. You can see it after the fact: the Converse response carries `serviceTier`, and CloudWatch publishes Bedrock metrics with the dimensions `ModelId`, `ServiceTier` (what was requested) and `ResolvedServiceTier` (what served the request).

## 24.2 The reserved tier is insurance, not a discount

The Reserved tier charges a fixed price per 1,000 tokens per minute (TPM) per hour of reservation. For Claude Haiku 4.5 on the geographic profile, the price is USD 0.066 per 1K input TPM-hour on a 1-month term and USD 0.0594 on a 3-month term. Output is USD 0.33 and USD 0.297. (The Price List's `Unit` column says "1M TPM Hour". Its description and the same SKU in the AmazonBedrockService offer say "per 1K TPM". CompanyASaaSProd's code uses the description, and the arithmetic below confirms it.)

**Formula 24.1:** A reservation of L input TPM costs L ÷ 1,000 × r per hour. Used fully for that hour, the same capacity would have cost L × 60 × p on demand. The reservation is cheaper only in hours whose load is at least r ÷ (60,000 × p) of L.

For Haiku 4.5: 0.066 ÷ (60,000 × 0.0000011) = **1.00** on the 1-month term and **0.90** on the 3-month term. A 1-month reservation is never cheaper than on-demand, even at 100 percent utilization. A 3-month reservation is cheaper only for capacity that is at least 90 percent busy, around the clock. Add the minimum reservation (100,000 input TPM and 10,000 output TPM) and CompanyASaaSProd's daytime-heavy traffic, and the reservation costs more than Standard for every class.

What it buys is assurance. Reserved capacity is separate from your on-demand quota, it targets 99.5 percent uptime, and it overflows to Standard instead of throttling. Treat its premium as the price of that assurance. Compare it with the cost of a throttled request, not with the token price.

## 24.3 Provisioned Throughput is for capacity you cannot get any other way

Nova Lite Provisioned Throughput costs USD 60.50 per model-unit-hour with no commitment, USD 55.00 on a 1-month term and USD 30.25 on a 6-month term [MEASURED]. That is USD 22,082 a month for one model unit on the 6-month term. CompanyASaaSProd's whole policy assistant costs USD 45 a month on demand.

AWS does not publish the throughput of a model unit. The pricing page tells you to ask your account team. The break-even is easy to state anyway: at Nova Lite's blended on-demand rate for the assistant (3,000 input and 300 output tokens per request), a 6-month model unit must carry about 396 million tokens an hour to break even. Before on-demand custom-model deployment existed ([Chapter 19](19-bedrock-model-customization-costs.md)), Provisioned Throughput was the only way to serve a custom model. Today it makes sense when you need guaranteed throughput above your on-demand quota for a model that has no Reserved tier.

**Allocating Provisioned Throughput hours.** [Chapter 12](12-joining-telemetry-to-the-bill.md)'s ledger leaves model-unit hours unattributed, because they are billed per hour, not per token. When a provisioned model serves more than one feature or tenant, allocate its cost the way [Chapter 13](13-cost-categories-and-split-cost-allocation.md) allocates a shared GPU node.

**Formula 24.2:** cost_f = H × r × (tokens_f ÷ capacity), and idle = H × r − Σ cost_f

- H is the number of model-unit hours.
- r is the hourly rate.
- tokens_f is the tokens that feature f sent through the provisioned model's ARN, from the invocation logs.
- capacity is the tokens the model units could have served, measured at saturation in a load test, because AWS does not publish it.

Features pay for what they used. The unused remainder goes to the owner who bought the commitment as *idle*. Do not spread idle across the features. If you do, a half-empty commitment looks like an expensive feature instead of an oversized purchase.

## 24.4 Worked example: a tier for each CompanyASaaSProd request class

[`ch24-bedrock-tiers/tier_planner.py`](../ch24-bedrock-tiers/tier_planner.py) prices six request classes ([`common/companyasaasprod_traffic.py`](../common/companyasaasprod_traffic.py)) under every mode their model offers. It keeps only the modes their latency tolerance and residency allow. CompanyASaaSProd's US tenants require processing in the United States, so global profiles are excluded ([Chapter 29](29-cross-region-inference-and-region-economics.md) tests that rule). Reserved levels are searched over a 5 percent grid of peak load, using a 730-hour weekday/weekend traffic shape whose peak is 3.3 times the mean.

The classes follow the service levels in Chapter 4. CompanyB's invoices must post within 30 minutes. Standard-plan invoices must post within 4 business hours, so a weekday arrival cannot wait for a batch job, which has no completion guarantee ([Chapter 28](28-batch-inference.md)). Standard-plan invoices that arrive on a weekend are different: their SLA clock starts on Monday morning. They are 11.2 percent of Standard-plan volume in the traffic shape, and they get their own class.

```bash
python3 ch24-bedrock-tiers/tier_planner.py
```

```
extraction-companyb (claude-haiku-4-5, minutes)
    batch                          2,969
    global                         5,398
    standard                       5,938  <- choice
    reserved-3m                    8,833
    reserved-1m                    9,556
extraction-standard (claude-haiku-4-5, hours)
    batch                          2,636
    global                         4,793
    standard                       5,272  <- choice
    ...
extraction-weekend (claude-haiku-4-5, deferrable)
    batch                            333  <- choice
    ...
assistant (nova-lite, interactive)
    batch                             23
    standard                          45  <- choice
    provisioned-6m (1 MU)         22,082
dq-classifier (nova-micro, minutes)
    standard                          10  <- choice
evaluation (claude-haiku-4-5, days)
    batch                            248  <- choice
All classes: standard $12,427/month; chosen modes $11,846/month (5% lower)
```

Volumes and token profiles are [ILLUSTRATIVE]. Prices are [MEASURED].

- **The latency contract decides almost everything.** Batch would halve extraction spend, but only weekend arrivals and evaluation can wait for it. Together they save USD 581 a month. A tier is not a setting you tune. It follows from a promise you made to a customer.
- **The promise is where the money is.** If the Standard plan's SLA were "next business day", all Standard-plan extraction could use Batch and save another USD 2,636 a month. That is a pricing-and-packaging question for the product team, and this table is the input it needs. Do not change the tier without changing the promise.
- **Global would save 9 percent, but residency rules it out.** Excluding it costs about USD 1,000 a month across the two weekday extraction classes. [Chapter 29](29-cross-region-inference-and-region-economics.md) asks whether every tenant really needs that restriction.
- **Model spend is a small share of CPSO.** All model tokens together are about USD 12,400 of the USD 162,440 CompanyASaaSProd spends each month after [Chapter 17](17-data-quality-as-a-cost-lever.md) (under 8 percent). Tier choice is worth doing because it is nearly free. It is not where the big money is.

## 24.5 Controls

The tier is chosen per request, so any caller can choose Priority. Two controls keep it deliberate:

- **Deny the expensive tiers by default.** [`scp-deny-priority-tier.json`](../ch24-bedrock-tiers/scp-deny-priority-tier.json) uses the `bedrock:ServiceTier` condition key (Amazon Bedrock User Guide, "Control access to service tiers"). It denies `priority` and `reserved` to every principal except the assistant's roles.
- **See the mode on the bill.** CUR 2.0 has no tier column. The mode is encoded in the usage type (`..._Batch-Units`, `-flex`, `-priority`, `_Reserved_`, `-ProvisionedThroughput-`, and `_Global` or `-cross-region-global` for scope). Query 24.1 ([`sql/24-01-bedrock-spend-by-mode.sql`](../ch24-bedrock-tiers/sql/24-01-bedrock-spend-by-mode.sql)) turns those spellings into a mode and scope per model, with each one's share of Bedrock spend. Usage-type spellings differ by model family, so the query matches on substrings and is tested against every spelling in the 2026-12-10 Price List snapshot.
- **Watch what actually served.** [`tier_metrics.py`](../ch24-bedrock-tiers/tier_metrics.py) sums `InputTokenCount` by `ServiceTier` and `ResolvedServiceTier`. Requests that asked for `reserved` but resolved to `default` overflowed the reservation and were billed at Standard. Overflow far above zero means the reservation is too small. Overflow of exactly zero, every hour, means it is too large.

## 24.6 Lab 24.1: Price your classes and check what served them

**Status:** [`tier_planner.py`](../ch24-bedrock-tiers/tier_planner.py), [`tier_metrics.py`](../ch24-bedrock-tiers/tier_metrics.py), [`snapshot_batch4.py`](../ch24-bedrock-tiers/snapshot_batch4.py) and Query 24.1 are [TESTED-OFFLINE]: 6 tests, using botocore Stubber for `GetMetricData`, fixture rows for the snapshot filter and DuckDB for the SQL. The live metric query and [`run_query_24.sh`](../ch24-bedrock-tiers/run_query_24.sh) on Athena are [UNTESTED].

### Prerequisites

- Python 3.11 with [`requirements.txt`](../requirements.txt) installed.
- For the metrics step: Bedrock traffic in us-east-1 during the last 7 days.
- For the query step: the CUR 2.0 table from Chapter 7.

### Least-privilege permissions

[`iam-policy-lab-24-1.json`](../ch24-bedrock-tiers/iam-policy-lab-24-1.json) grants `cloudwatch:GetMetricData` and `cloudwatch:ListMetrics`. The query step uses [Chapter 7](07-cur2-data-exports-athena.md)'s `iam-policy-lab-7-1-operator.json`. The snapshot step calls the public Price List and needs no credentials.

### Execution

```bash
cd ch24-bedrock-tiers
python3 -m pytest -q
python3 snapshot_batch4.py /tmp/batch4-check.json        # optional: re-download and compare with the committed snapshot
python3 tier_planner.py
python3 tier_metrics.py --days 7
PERIOD=2026-11 CUR_DB=finops CUR_TABLE=cur2 ./run_query_24.sh
```

### Expected output [SIMULATED OUTPUT]

```
{"series": "us.anthropic.claude-haiku-4-5-20251001-v1:0 default default", "input_tokens": 1453221904}
{"series": "us.amazon.nova-lite-v1:0 default default", "input_tokens": 126408222}
{"reserved_overflow_share": null}
```

A `null` overflow share means nothing requested the Reserved tier. Query 24.1 then returns one row per model, mode and scope:

```
| model            | mode     | scope      | cost_usd  | share_of_bedrock |
| Claude Haiku 4.5 | standard | geographic |  11210.43 | 0.9463           |
| Claude Haiku 4.5 | batch    | geographic |    581.20 | 0.0491           |
| Nova Lite        | standard | geographic |     45.12 | 0.0038           |
| Nova Micro       | standard | geographic |      9.87 | 0.0008           |
```

### Cost exposure

CloudWatch `GetMetricData` costs USD 0.01 per 1,000 metrics requested ([Chapter 11](11-application-telemetry.md)). One run requests a handful of metrics and costs under USD 0.01. Athena charges USD 5 per TB scanned with a 10 MB minimum per query ([Chapter 7](07-cur2-data-exports-athena.md)). Query 24.1 scans one month of the CUR table, a few hundred MB for CompanyASaaSProd, so under USD 0.01.

### Cleanup

None.

## 24.7 Verification checklist

- [ ] Every request class has a written latency tolerance, taken from the customer SLA, and a residency rule. Its tier follows from them.
- [ ] Tiers are checked against the model card and the Price List, not assumed from another model.
- [ ] Reserved and Provisioned Throughput purchases cite the assurance they buy, and are not justified as discounts. Formula 24.1 is in the approval.
- [ ] `bedrock:ServiceTier` denies Priority and Reserved to callers that should not use them.
- [ ] `ResolvedServiceTier` is monitored for Reserved overflow.
- [ ] Query 24.1 runs monthly, and its mode shares match the plan from [`tier_planner.py`](../ch24-bedrock-tiers/tier_planner.py).
