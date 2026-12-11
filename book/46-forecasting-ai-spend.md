# Chapter 46. Forecasting AI Spend

> **Field decision.** Which drivers predict our AI spend best?

## 46.1 Why AI spend is hard to forecast

A spend forecast extrapolates the past. AI spend breaks that assumption in two ways that this book has caused on purpose.

- **Unit costs step down when decisions land.** CompanyASaaSProd's assistant fell 70 percent in two months (Chapters 39 and 40). Its agent fell by half in one ([Chapter 42](42-controlling-agent-loops.md)).
- **Volume steps up when tenants arrive.** CompanyC added half again to the page volume in the month it went live.

Neither change is visible in the spend series before it happens. Both were known in advance to someone: the engineer who scheduled the change, and the account team that signed the tenant.

Finance needs a forecast for three things:

- the budget ([Chapter 48](48-budgets-and-guardrails-on-spend.md));
- commitments, which must not be sized on spend that is about to disappear ([Chapter 36](36-commitments-for-ai-compute.md));
- tenant pricing ([Chapter 50](50-chargeback-and-pricing-ai-features.md)).

The field decision is which inputs to build the forecast from.

## 46.2 Formula 46.1: the driver forecast

```
spend(m) = fixed platform
         + Σ over features f of  volume_f(m) × unit cost_f(m)
volume_f(m)    = organic trend of the feature's driver (6 months)  +  onboarded and signed tenants' volume
unit cost_f(m) = last month's unit cost × every scheduled decision that lands by month m
```

The drivers per feature are those that Chapters 44 and 45 found to cause cost:

- **pages** for extraction, not invoices;
- **questions** for the assistant;
- **exceptions** for the agent.

Two inputs are not drivers but logs:

- the **decision log**, every approved change with its expected unit-cost effect and date ([Chapter 51](51-finops-governance-for-ai.md));
- the **sales pipeline**, every signed tenant with its start month and expected volume.

## 46.3 Worked example: a rolling-origin backtest

[`forecasting.py`](../ch46-forecasting/forecasting.py) builds 24 months of CompanyASaaSProd's AI spend [ILLUSTRATIVE], from December 2024 to November 2026. The history contains:

- organic growth of 1.2 percent a month;
- a ± 5 percent quarterly cycle;
- CompanyC's onboarding;
- a mid-size tenant in mid-2026;
- six of the book's decisions, on their dates.

It then forecasts 1 to 3 months ahead from every month between June 2025 and August 2026, and scores each forecast against what happened.

```bash
python3 ch46-forecasting/forecasting.py
```

```
Rolling-origin backtest, horizons 1-3 months, origins Jun 2025 to Aug 2026:
  trend            MAPE  10.7%   bias  +3.0%   worst +33.9%   (48 forecasts)
  invoices         MAPE  11.9%   bias  +8.2%   worst +41.9%   (48 forecasts)
  drivers_blind    MAPE  11.7%   bias  +6.8%   worst +40.2%   (48 forecasts)
  drivers_invoices MAPE   4.9%   bias  -0.1%   worst +11.7%   (48 forecasts)
  drivers          MAPE   4.7%   bias  +0.9%   worst -12.5%   (48 forecasts)
```

The methods are:

| Method | What it does |
|---|---|
| `trend` | A linear trend on the spend series. It stands in for any method that models spend from its own history, including Cost Explorer's `GetCostForecast`. |
| `invoices` | Spend per invoice × an invoice forecast. |
| `drivers_blind` | Formula 46.1 without the decision log and the pipeline. |
| `drivers_invoices` | Formula 46.1 with invoices instead of pages for extraction. |
| `drivers` | Formula 46.1 as written. |

What the backtest shows:

- **Per-feature drivers on their own add nothing.** `drivers_blind` (11.7 percent) is no better than a trend on spend (10.7 percent). Both learn about a step only after it has happened, and then extrapolate it as if it were a slope. That is why their worst errors are over 30 percent, always in the months after a step.
- **The decision log and the pipeline cut the error by more than half.** With them, MAPE falls to 4.7 percent, bias to under 1 percent, and the worst month to −12.5 percent. Formula 46.1 matters less for its drivers than for the slot it gives to *known future steps*.
- **Pages against invoices hardly matter in aggregate.** The pipeline already carries each new tenant's pages per invoice. Pages matter for tenant forecasts and statements ([Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)), and when the page mix drifts without a new tenant.

The forecast made at the end of November undershoots the simulated actuals by 5 to 9 percent:

```
Forecast from Nov 2026 (Dec, Jan, Feb):
  trend     $22,863  $22,187  $21,511
  drivers   $22,625  $22,444  $24,258
  actual*  $23,715  $24,319  $26,614   (*simulated future)
```

Most of the gap is the quarterly cycle, which Formula 46.1 does not model yet. With two years of clean history, CompanyASaaSProd adds a seasonal factor per driver. Adding it earlier makes things worse: in the author's trial, a naive seasonal factor raised MAPE from 4.7 to 9.8 percent, because last year's months contain steps. Still, the driver forecast catches the February onboarding, and the trend forecast predicts decline.

## 46.4 Where Cost Explorer's forecast fits

`GetCostForecast` returns a mean forecast and, if asked, a prediction interval (`PredictionIntervalLevel` 51 to 99). It forecasts from past costs, so it sees the steps only afterwards, like `trend`. Its time period must start no later than today, so a three-month forecast made on 10 December covers the rest of December and then three whole months. Each call costs USD 0.01.

CompanyASaaSProd records it every month next to its own forecast, for two reasons. It is a free second opinion with an interval. And a large gap between the two forecasts is itself a signal: usually a step in the decision log or the pipeline that one of them does not know about.

## 46.5 The decision

The answer to the field decision: **the drivers that predict AI spend best are each feature's activity driver (pages, questions, exceptions), plus two logs, the decisions and the signed tenants, that tell the forecast about steps before they happen.** Without the logs, drivers are no better than a trend.

CompanyASaaSProd's forecasting rules:

1. **Every approved change enters the decision log with a date and an expected unit-cost multiplier.** The forecast then reflects it the month it lands, and Query 46.1 shows whether the multiplier was right.
2. **Every signed tenant enters with its start month, volume and pages per invoice.**
3. **Each month, three forecasts are recorded:** drivers, Cost Explorer, and drivers without logs. Query 46.1 scores them by horizon. If the driver forecast stops beating the others, the logs are incomplete.
4. **Commitments are sized on the driver forecast, never on the trend.** On a history like CompanyASaaSProd's, a trend-sized commitment would lock in spend that the decision log already says will go away ([Chapter 36](36-commitments-for-ai-compute.md)).

## 46.6 Prove it in production

Query 46.1 joins the forecasts table to each closed month's actual spend in the AI account. It reports MAPE, bias and prediction-interval coverage by method, scope and horizon.

```sql
-- excerpt; full query in ch46-forecasting/sql/46-01-forecast-error.sql
SELECT method, scope, horizon, COUNT(*) AS forecasts,
       ROUND(AVG(ABS(err)), 4) AS mape, ROUND(AVG(err), 4) AS bias,
       ROUND(AVG(inside), 2) AS interval_coverage
FROM scored GROUP BY 1, 2, 3 ORDER BY method, scope, horizon;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

An 80 percent interval should contain about 80 percent of actuals. If it contains much less, the interval is too narrow to plan against.

## 46.7 Lab 46.1: Record Cost Explorer's forecast next to yours

### Prerequisites

- Cost Explorer enabled.
- The `feature` cost allocation tag activated ([Chapter 9](09-tagging-strategy.md)).
- An S3 bucket for forecasts, catalogued as `forecasts` in Athena.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch46-forecasting/iam-policy-lab-46-1.json`](../ch46-forecasting/iam-policy-lab-46-1.json) allows:

- `ce:GetCostForecast`, which supports no resource-level scoping;
- `s3:PutObject` under `forecasts/`;
- `kms:GenerateDataKey` through S3.

### Execution

```python
import boto3, datetime as dt, cost_forecast as cf, forecasting
ce = boto3.client("ce", region_name="us-east-1")
start, end = cf.forecast_window(dt.date.today())
rows = []
for feature in ("extraction", "assistant", "agent"):
    rows += cf.rows(str(dt.date.today()), "ce", feature, cf.ce_forecast(ce, start, end, feature_tag=feature))
rows += cf.rows(str(dt.date.today()), "drivers", "ai", MY_DRIVER_FORECASTS)   # from forecasting.forecast with your data
cf.record(boto3.client("s3"), "companyasaasprod-finops-111122223333", str(dt.date.today()), rows)
```

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
forecasts/made_on=2026-12-10/forecasts.csv  (16 rows: 3 features x 4 periods from Cost Explorer, 4 driver rows)
```

### Cost exposure

Three `GetCostForecast` calls a month cost USD 0.03.

### Cleanup

None. The forecasts table is how forecast accuracy gets measured.

## 46.8 Verification checklist

- [ ] The forecast is built from per-feature activity drivers, not from the spend series alone.
- [ ] A decision log records every approved cost change with its date and expected effect, and the forecast reads it.
- [ ] Signed tenants enter the forecast with their start month and volume profile.
- [ ] Forecast error is tracked by method and horizon every month, including the prediction interval's coverage.
- [ ] Commitments and budgets are sized on the driver forecast.
