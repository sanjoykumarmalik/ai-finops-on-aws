# Chapter 50. Chargeback and Pricing AI Features

> **Field decision.** Do we charge per seat, per outcome, or per token, and what margin do we need?

## 50.1 Two kinds of charging

Chargeback has two audiences, and this chapter treats them in order.

- **Internal chargeback** moves AI cost onto the budgets of the teams that cause it. CompanyASaaSProd does this with the tools it already has: [Chapter 44](44-allocating-shared-platform-costs.md)'s activity allocation for the shared pool and [Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)'s tenant statement for usage. Two rules settle most internal disputes:
  - Charge at **amortized** cost, so a team pays for the commitments bought on its behalf. Unused commitment stays with the buyer (Chapters 24 and 36).
  - Never spread **unattributed** cost. It stays visible on the FinOps team's line until the ledger fixes it ([Chapter 12](12-joining-telemetry-to-the-bill.md)).
- **External pricing** decides what tenants pay. That is where the field decision lives, because a pricing scheme decides who absorbs each kind of cost variation: the customer or CompanyASaaSProd.

## 50.2 What CompanyASaaSProd's cost of goods is

[`pricing.py`](../ch50-chargeback/pricing.py) builds cost of goods sold (COGS) per tenant for November with Formula 3.5's terms, after the decisions already approved:

- **AI cost** from [Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)'s tenant statement, plus [Chapter 25](25-model-selection-and-routing.md)'s routing policy D. Policy D sends novel invoices to Sonnet 5.5, so the extraction model costs USD 21,822 a month instead of USD 11,598. The difference is split by extraction tokens.
- **Extraction reviews** at policy D's rate of 0.49 percent of invoices. Each is 4 minutes of an AP specialist at USD 45 an hour, so USD 3.00 a review.
- **Escape rework** at policy D's escape rate of 0.17 percent, USD 30 each ([Chapter 3](03-ai-unit-economics.md)). Reviews and escapes are split by each tenant's relative review rate [ILLUSTRATIVE].
- **Exception handling:** the human and wrong-resolution cost per exception from [Chapter 41](41-the-cost-anatomy-of-agents.md) (USD 3.91 after workflow-then-agent), times each tenant's exception-cost factor from Chapter 45.

```bash
python3 ch50-chargeback/pricing.py
```

```
COGS per tenant, November [ILLUSTRATIVE human rates; AI from Chapter 45]
  tenant            AI  reviews   rework  exceptions     total  /invoice   floor   price
  t-companyb    13,350    7,086   24,582      85,604   130,622    0.2177   0.726    0.75
  t-companyc     7,637    5,905   20,485      52,842    86,869    0.3475   1.158    1.20
  t-companyd     1,065      664    2,305      11,625    15,659    0.3132   1.044    1.25
  t-longtail     6,662    3,986   13,828      66,052    90,528    0.3018   1.006    1.25
  AI is 8.9% of COGS; rework 18.9%; exceptions 66.8%
```

**AI is 8.9 percent of COGS.** Fifty chapters of this book have been about that 8.9 percent, and it matters, because the AI is what keeps the other 91 percent from being larger. Policy D is the proof: it doubles extraction's model spend and pays for it several times over in reviews and rework. But a pricing scheme built on AI cost alone would price the wrong thing. The large cost drivers are exceptions and rework, and their cost per invoice differs by tenant.

CompanyC costs USD 0.35 an invoice to serve, 60 percent more than CompanyB:

- 3.4 pages per invoice;
- twice CompanyB's review and escape rates;
- more exceptions per invoice.

## 50.3 Three schemes, one revenue

[`pricing.py`](../ch50-chargeback/pricing.py) calibrates three schemes to the same total revenue, USD 1,187,500 a month, so they differ only in who pays it.

- **Per outcome:** a price per invoice posted correctly within SLA, by plan. Enterprise is USD 0.75, Growth USD 1.20 and Starter USD 1.25 [ILLUSTRATIVE].
- **Per seat:** a price per AP user at the tenant.
- **Per token:** AI cost passed through with one markup.

```
Gross margin per tenant, schemes calibrated to the same revenue (USD 1,187,500/month):
  scheme        t-companyb  t-companyc  t-companyd  t-longtail
  per seat          -43.3%      -52.5%      -14.5%       91.2%
  per outcome        71.0%       71.0%       74.9%       75.9%
  per token          76.3%       72.5%       64.4%       67.1%
  per token needs a markup of 41x on AI cost to earn the same revenue
  per seat: a 25% automation gain cuts seat revenue by 20%
```

**Per seat** loses money on the three largest customers and makes it all back on the long tail. Volume per seat varies twentyfold between CompanyB and a small customer, and cost follows volume. Worse, it punishes success. Every exception the agent resolves is AP work a customer no longer needs a person for, so seats fall as CompanyASaaSProd improves. A 25 percent automation gain would cut seat revenue by about 20 percent [ILLUSTRATIVE elasticity].

**Per token** tracks volume, so its margins look closer to the others. It fails on two other counts.

- **No buyer would accept the markup.** CompanyASaaSProd would bill 41 times its model cost, on an invoice that names tokens and models. AP buyers buy posted invoices, not tokens.
- **Its margins depend on the wrong cost.** CompanyD and the long tail fall below target because their exception cost per token is high, and tokens cannot see that.

Per-token pricing fits a product whose COGS *is* tokens, such as an API. CompanyASaaSProd's is not.

**Per outcome** keeps every tenant above 70 percent. It also keeps the gains: when [Chapter 42](42-controlling-agent-loops.md) cut agent spend, the price did not change, so the margin rose. That is the incentive the business wants, since the AI team's savings show up as margin.

## 50.4 What margin we need

Formula 50.1 sets the floor:

```
floor per outcome = COGS per outcome ÷ (1 − target gross margin)
```

CompanyASaaSProd's target is 70 percent [ILLUSTRATIVE], a common SaaS gross-margin norm. The target has to cover what moves between annual price reviews:

| CompanyC's margin at USD 1.20 | |
|---|---|
| today | 71.0% |
| if AI cost doubles | 68.5% |
| if human cost per exception rises 10% | 69.3% |
| if rework per escape rises 10% | 70.4% |

No single cost dominates the risk any more. A doubling of model prices and a 10 percent rise in exception handling cost both push CompanyC below target. The buffer must be sized on all three, and two of them are human costs that [Chapter 41](41-the-cost-anatomy-of-agents.md)'s agent and [Chapter 25](25-model-selection-and-routing.md)'s routing hedge.

The plan prices were set from the floors. CompanyB's floor is USD 0.73 and CompanyC's is USD 1.16, so Enterprise is USD 0.75 and Growth USD 1.20, each about one point above target. Growth costs nearly as much as Starter because of who is in it. When a second Growth tenant signs with fewer pages per invoice, CompanyASaaSProd will move Growth to a base price plus a page-band surcharge rather than price every Growth tenant like CompanyC.

### Add-ons

Formula 50.2 prices options the same way:

```
floor per month = added COGS per month ÷ (1 − target gross margin)
```

```
Add-ons (Formula 50.2):
  per-tenant GL model (Chapter 32)                     USD +197/month -> price floor USD 657/month (premium feature)
  'next business day' SLA (Chapters 24, 28)            USD -2,636/month = USD -0.0044 per invoice -> too small to offer as a discount
  Regional residency for starter tenants (Chapter 29)  USD +382/month = USD +0.0011 per invoice -> included in plan price
```

Three promises from earlier chapters are settled here.

- **Per-tenant GL models** ([Chapter 32](32-multi-tenant-hosting-with-inference-components.md)) become a premium feature at USD 750 a month, above the USD 657 floor.
- **A "next business day" SLA** would let batch save USD 2,636 a month ([Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md)). That is 0.4 cents an invoice, about a third of a percent of a Starter price. No customer changes their SLA for that, so CompanyASaaSProd does not offer it.
- **Regional residency** ([Chapter 29](29-cross-region-inference-and-region-economics.md)) costs a tenth of a cent an invoice. It is included in every plan.

## 50.5 The decision

The answer to the field decision: **charge per outcome, the invoice posted correctly within SLA, with plan prices set at least at Formula 50.1's floor for a 70 percent gross margin. Size the margin buffer on every cost that can move it, which for CompanyASaaSProd means exception handling and rework as much as tokens.**

The rules that follow:

1. **Each plan's price is checked against the highest-cost tenant in the plan, every month,** with Query 50.1. A tenant below target triggers a repricing conversation at renewal, not a mid-contract change.
2. **Pages per invoice and exception rate enter the quote** for every new enterprise or growth tenant. [Chapter 49](49-showback.md)'s digest flags a new tenant at twice the pages that was not repriced.
3. **Add-ons are priced only when their floor is material** to the customer; smaller costs are absorbed.
4. **Internal chargeback is at amortized cost and leaves unattributed visible.**

## 50.6 Prove it in production

Query 50.1 joins [Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)'s statement, a table of human cost per tenant (reviews, rework and exception handling), and revenue. It reports margin, price per outcome and the Formula 50.1 floor.

```sql
-- excerpt; full query in ch50-chargeback/sql/50-01-tenant-margin.sql
SELECT tenant_id, outcomes, ROUND(revenue_usd, 2) AS revenue_usd, ROUND(ai_cost, 2) AS ai_cost_usd,
       ROUND(human_usd, 2) AS human_usd, ROUND(1 - cogs / revenue_usd, 4) AS gross_margin,
       ROUND(revenue_usd / outcomes, 4) AS price_per_outcome,
       ROUND(cogs / outcomes / (1 - ${target_margin}), 4) AS floor_per_outcome,
       CASE WHEN 1 - cogs / revenue_usd < ${target_margin} THEN 'below target' ELSE 'ok' END AS status
FROM m ORDER BY gross_margin;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

The human cost table comes from the review and exception queues' time tracking, not from AWS. If it is missing, margin per tenant is a guess. In CompanyASaaSProd's case that guess would cover 91 percent of COGS.

## 50.7 Lab 50.1: Meter outcomes to AWS Marketplace

CompanyASaaSProd sells its Starter plan through AWS Marketplace with a usage dimension `invoices_posted`. Every hour, [`metering.py`](../ch50-chargeback/metering.py) reports each Marketplace tenant's posted invoices with `BatchMeterUsage`.

### Prerequisites

- A SaaS product listed in AWS Marketplace with the dimension `invoices_posted`.
- Each buyer's AWS account ID and license ARN, from the Agreements feed. New integrations must use `CustomerAWSAccountId` and `LicenseArn`; `CustomerIdentifier` is not supported for them.
- Hourly counts of successful invoices per tenant from the outcomes table.
- Python 3.11+ and boto3, running in the seller account.

### Least-privilege permissions

[`ch50-chargeback/iam-policy-lab-50-1.json`](../ch50-chargeback/iam-policy-lab-50-1.json) allows `aws-marketplace:BatchMeterUsage`, which supports no resource-level scoping.

### Execution

```python
import boto3, datetime as dt, metering as me
hour = dt.datetime(2026, 12, 10, 14, tzinfo=dt.timezone.utc)
licenses = {"t-companyd": ("444455556666", "arn:aws:license-manager::294406891311:license:l-0123456789abcdef0123456789abcdef")}
recs = me.records(hour, {"t-companyd": 212}, licenses)
print(me.meter(boto3.client("meteringmarketplace", region_name="us-east-1"), recs))
```

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

Three rules from the API reference matter for billing correctness:

- records 24 hours or more after the event are rejected, and a month closes at 06:00 UTC on the 1st;
- identical requests are idempotent, so retrying an hour cannot double-bill;
- `UnprocessedRecords` must be retried, which `meter()` does.

### Expected output [SIMULATED OUTPUT]

```
{'Success': 1}
```

### Cost exposure

AWS charges nothing for the metering call itself. Marketplace listing fees are a share of what buyers pay, under your seller agreement. **This lab bills a real customer** when run against a live listing. Run it against a limited (test) listing first.

### Cleanup

None. Metering records cannot be deleted; a wrong record is corrected with the buyer through AWS Marketplace.

## 50.8 Verification checklist

- [ ] COGS per tenant includes review, rework and exception cost, not only AI cost.
- [ ] The pricing unit is the business outcome the customer buys, and its price is above Formula 50.1's floor for the costliest tenant in each plan.
- [ ] The margin buffer is sized on the cost that varies most, measured, not assumed.
- [ ] Add-ons are priced from Formula 50.2, or absorbed when their floor is immaterial.
- [ ] Margin per tenant is reported monthly, and renewals use it.
- [ ] Internal chargeback uses amortized cost and keeps unattributed cost visible.
