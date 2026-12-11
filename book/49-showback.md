# Chapter 49. Showback

> **Field decision.** What do we show to whom, and how often?

## 49.1 A report is worth what it changes

Showback means showing teams the cost they cause without charging them for it. [Chapter 50](50-chargeback-and-pricing-ai-features.md) deals with charging. A showback report has value only when three things are true:

- **its reader owns a lever** that changes the number;
- **it arrives before the cost of not acting grows large;**
- **it shows the number the lever moves.** For an engineer that is cost per successful outcome (CPSO) for their feature, not the bill.

Chapters 47 and 48 handle the fast, large events: anomalies that page someone or stop spend. Showback handles the slow, small ones, the **unit-cost regressions**:

- a prompt that grew;
- a cache that went cold;
- a retrieval setting someone raised.

Each costs tens of dollars a day, far below any anomaly threshold, and persists until someone notices.

## 49.2 Why a spend report is not enough

[`showback.py`](../ch49-showback/showback.py) builds one month for CompanyASaaSProd [ILLUSTRATIVE] in which:

- volume grew 12 percent for extraction, 5 percent for the assistant and 3 percent for the agent;
- a decision cut extraction's cost per outcome by 8 percent;
- two regressions raised the assistant's by 40 percent and the agent's by 15 percent.

```bash
python3 ch49-showback/showback.py
```

```
Masking [ILLUSTRATIVE]: total spend +5.4% vs budget +6% -> green; unit cost per outcome: extraction -8%, assistant +40%, agent +15%
```

The budget report is green. Two of three features got worse per outcome. Extraction is 89 percent of model spend, so its saving hides the others, and volume growth hides everything. **A spend-versus-budget view cannot show a unit-cost regression while volume grows.** Engineering showback must be CPSO per feature.

## 49.3 Formula 49.1: cadence

```
value = Σ over regressions r  freq_r × excess_r per day × (days unnoticed without the report − lag)
        − reading cost − tool cost
lag   = data lag + cadence ÷ 2 + time to act
```

CompanyASaaSProd's regression history [ILLUSTRATIVE], each tied to a chapter that created the lever:

| Regression | Excess a day | A year |
|---|---|---|
| extraction prompt grows 18% ([Chapter 26](26-prompt-and-output-token-budgets.md)) | USD 45.00 | 3 |
| tenant cache affinity 0.9 to 0.7 (Chapters 27, 29) | USD 5.60 | 2 |
| retrieval k raised from 8 to 16 ([Chapter 40](40-retrieval-quality-versus-cost.md)) | USD 12.00 | 2 |
| agent turn cap raised for one category ([Chapter 42](42-controlling-agent-loops.md)) | USD 20.00 | 2 |
| new tenant at 2× pages per invoice, not repriced ([Chapter 50](50-chargeback-and-pricing-ai-features.md)) | USD 25.00 | 2 |

The last one belongs to the account team, not engineering, and is left out of the engineering options. Without showback, the quarterly business review finds a regression after about 90 days.

Six feature owners and leads read engineering showback, at USD 100 an hour.

```
Formula 49.1, engineering showback options (USD a year):
  option                      lag days    caught   reading     tool       net
  daily dashboard                  2.5    18,392    12,500    3,701     2,192
  weekly exception digest          6.5    17,552     2,600       12    14,940
  monthly review meeting          25.0    13,663     7,200        0     6,463
```

Three findings.

1. **Daily is too often.** It catches regressions four days sooner than weekly, which is worth USD 840 a year. It costs almost five times the reading time, plus a dashboard seat for each reader.
2. **Monthly is too late, and the meeting is expensive.** A one-hour monthly review costs more reading time than a weekly email that takes five minutes.
3. **The weekly digest wins because it shows exceptions only.** If no feature's CPSO moved by 10 percent or more, the email says so in one line, and nobody spends time on it. A digest that lists every number every week becomes a dashboard by email, and people stop reading it.

## 49.4 What each audience sees

| Audience | Question they own | What they see | How often | Channel |
|---|---|---|---|---|
| Feature owners | Did my unit cost move, and why? | CPSO per feature, exceptions only (Query 49.1) | weekly | email digest |
| On call | Is something burning now? | [Chapter 47](47-anomaly-detection.md) alerts | real time | pager |
| Finance | Does it reconcile? Is the forecast right? | bill total, tenant statements ([Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)), forecast error ([Chapter 46](46-forecasting-ai-spend.md)) | monthly | Quick Sight |
| Account teams | Is each tenant profitable? | tenant statement and margin per tenant ([Chapter 50](50-chargeback-and-pricing-ai-features.md)) | monthly | Quick Sight |
| Platform team | Is the shared pool fair, and is it shrinking? | pool by component, allocation by driver ([Chapter 44](44-allocating-shared-platform-costs.md)) | monthly | Quick Sight |
| Executives | Is AI getting cheaper per outcome? | CPSO trend by product, gross margin | quarterly | one page |

Monthly data is reconciled data. Finance, account teams and the platform team look at numbers after the invoice closes, from [Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)'s statement, so every figure they see ties to the bill. Engineering's weekly digest comes from the ledger before close. It is labelled as such, and its numbers can move by up to 1 percent when the month closes ([Chapter 12](12-joining-telemetry-to-the-bill.md)'s unattributed limit).

### What the dashboards cost

On the pricing date, Amazon Quick Suite organization plans were the way to get Quick Sight dashboards:

- **Essentials**, USD 3 a user a month, can view and interact with dashboards. It matches the Price List's Reader row.
- **Enterprise**, USD 40, can also author them.
- SPICE costs USD 0.38 a GB-month.
- Each account pays an **infrastructure fee of USD 250 a month**, which is not in the Price List offer.

```
Quick Suite for 19 monthly readers + 2 authors + 1 GB SPICE: $387.38/month (account fee $250); if the fee is already paid: $137.38
```

The account fee is two thirds of the cost. If CompanyASaaSProd's company already runs Quick Suite, the dashboards cost USD 137 a month. If not, ask whether the monthly audiences could take a PDF of [Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)'s statement instead, and buy Quick Sight only when account teams need to drill into tenants. CompanyASaaSProd's company has Quick Suite for other teams, so it uses it.

## 49.5 The decision

The answer to the field decision: **show each audience the unit metric it can move, at the cadence of its decisions, and only when it moved.**

- **Feature owners:** a weekly exception digest of CPSO per feature, with an owner reply expected by Friday.
- **Finance, account teams and the platform team:** reconciled monthly views after close.
- **Executives:** quarterly, one page.
- **On call:** alerts, not showback.

Every digest exception gets a cause in the reply: a decision-log entry (expected), a regression (fix it), or a mix change (explain it). Those replies are the input to [Chapter 46](46-forecasting-ai-spend.md)'s decision log and to the regression table above. The table is how next year's Formula 49.1 gets real numbers.

## 49.6 Prove it in production

Query 49.1 computes CPSO per feature and week from the [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger and the outcomes table. It returns only features whose CPSO moved by at least the threshold against the previous four weeks.

```sql
-- excerpt; full query in ch49-showback/sql/49-01-weekly-cpso-exceptions.sql
SELECT feature, CAST(week AS DATE) AS week, ROUND(cost, 2) AS cost_usd, successes,
       ROUND(cpso * 1000, 4) AS cpso_per_1k, ROUND(prior_cpso * 1000, 4) AS prior_cpso_per_1k,
       ROUND(cpso / prior_cpso - 1, 3) AS change
FROM trend
WHERE prior_weeks = 4 AND cost >= ${min_cost} AND abs(cpso / prior_cpso - 1) >= ${threshold}
ORDER BY week DESC, abs(cpso / prior_cpso - 1) DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

Measure showback the way Formula 49.1 does:

- **days to cause:** from the start of a regression to the owner's reply;
- **share of exceptions with a reply** by Friday;
- **regressions found elsewhere first,** by the quarterly review or [Chapter 47](47-anomaly-detection.md)'s detectors.

If the reply rate falls below about 80 percent, the digest is too noisy: raise the threshold or `min_cost`.

## 49.7 Lab 49.1: The weekly digest and the monthly dataset

### Prerequisites

- The [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger and the outcomes table in Athena, and Query 49.1 rendered for them.
- An SNS topic `companyasaasprod-feature-owners`, with one email subscription per owner.
- For the monthly dataset: a Quick Suite account with an Athena data source `companyasaasprod-athena` and Query 45.1's output table.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch49-showback/iam-policy-lab-49-1.json`](../ch49-showback/iam-policy-lab-49-1.json) allows `sns:Publish` to the owners' topic. It also allows creating, describing and deleting the one dataset and its refresh schedule, and passing the one data source. Running Athena uses [Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)'s policy.

### Execution

```python
import boto3, digest, sqltest
sql = sqltest.render("ch49-showback/sql/49-01-weekly-cpso-exceptions.sql", ledger_table="cost_ledger",
                     outcomes_table="outcomes", threshold="0.1", min_cost="20")
text = digest.weekly_digest(boto3.client("athena"), sql, "finops", "2026-12-07")
print(text)
digest.publish(boto3.client("sns"), "arn:aws:sns:us-east-1:111122223333:companyasaasprod-feature-owners", "2026-12-07", text)
digest.monthly_dataset(boto3.client("quicksight"), "111122223333",
                       "arn:aws:quicksight:us-east-1:111122223333:datasource/companyasaasprod-athena",
                       "SELECT tenant_id, line, cost, period FROM tenant_statement")
```

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS. Schedule the digest weekly on Monday morning, for example with an EventBridge Scheduler rule that runs it as a Lambda function.

### Expected output [SIMULATED OUTPUT]

```
CompanyASaaSProd AI unit costs, week of 2026-12-07: 1 exception(s)

- assistant: USD 2.94 per 1K successful outcomes, +40% vs the 4 weeks before (USD 2.10); weekly cost USD 106

Owner: reply with the cause (decision log entry, regression, or volume mix) by Friday.
```

### Cost exposure

Athena scans of the ledger: a few cents a week. SNS email: free at this volume. The Quick Sight dataset: SPICE at USD 0.38 a GB-month, plus seats and the account fee as above if you do not already have them.

### Cleanup

Delete the dataset (`delete_data_set` removes its schedule) and the SNS subscriptions if this was a trial.

## 49.8 Verification checklist

- [ ] Engineering showback is CPSO per feature, not spend against budget.
- [ ] Each audience's report answers a question it owns, at the cadence of its decisions.
- [ ] The weekly digest shows exceptions only, and each exception gets a cause.
- [ ] Monthly views use reconciled, post-close data; weekly numbers are labelled as pre-close.
- [ ] Dashboard seats and the account fee are counted against the value of the reports.
- [ ] Days to cause and the reply rate are measured.
