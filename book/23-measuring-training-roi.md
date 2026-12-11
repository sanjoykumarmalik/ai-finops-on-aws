# Chapter 23. Measuring Training Return on Investment

> **Field decision.** Did the model version you shipped earn back what it cost, and when should you pay to retrain it?

## 23.1 From forecast to ledger

[Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) approved the fine-tuned Nova Lite on a forecast: USD 8,497 a month of savings, payback in month 2. Chapters 19 to 22 priced the work behind it. This chapter closes the loop. It measures what the version actually saved, using the same CPSO ledger that measures everything else. It then turns the measurement into a rule for when to retrain.

Two disciplines make this possible, and both were set up earlier:

1. **Every cost of a version carries its tag.** Training jobs, custom models, deployments and evaluation jobs carry `model_version` and `experiment` tags (Chapters 19, 20 and 22). Query 19.1 and Query 22.1 return the costs of one version.
2. **Every outcome is attributed to the model key that produced it.** [Chapter 12](12-joining-telemetry-to-the-bill.md)'s ledger allocates each trace's cost to its model key. An application inference profile, a custom-model deployment ARN and a provisioned-model ARN are each a separate key, so two versions never share a ledger line. Query 23.1 joins the ledger to outcomes by version and week.

## 23.2 Realized ROI

**Formula 23.1:** gain = Σ over live months of (CPSO before − CPSO of the version) × successful outcomes. ROI = (gain − cost) ÷ cost, where cost = training + evaluation + storage + engineering + canary exposure.

```bash
python3 ch23-training-roi/training_roi.py
```

```
Realized ROI, FT Nova Lite v1, first 4 live months [SIMULATED measurements]
  cost training           560
  cost evaluation       1,814
  cost storage             16
  cost engineering     14,400
  cost canary           1,800
  gain 29,648; net 11,059; ROI 0.6x; payback month 3
```

The monthly CPSO values come from Query 23.1 and are [SIMULATED OUTPUT]: 0.1652, 0.1655, 0.1661, 0.1668, against a baseline of 0.1721. Engineering is the 120 hours [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) assumed. Evaluation is two [Chapter 22](22-cost-of-experimentation-and-evaluation.md) runs, one before the canary and one before full rollout.

Two things differ from the forecast.

- **The saving shrinks month by month.** The forecast was USD 8,497 a month. The realized average is USD 7,412, and month 4 is USD 6,335. The version is decaying. New suppliers, new templates and tax-rule changes arrive after the training cut-off, and first pass slides. [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md)'s model assumed a fixed quality profile. Real models do not keep one.
- **Payback slipped from month 2 to month 3.** The investment is still sound, with an ROI of 0.6 in four months. A forecast that ignores decay will always look better than the result, and a team that never measures the result will keep approving such forecasts.

## 23.3 When to retrain

Retraining restores quality and costs money each time. CompanyASaaSProd's cost per retrain is K = USD 6,267: training USD 560, 40 engineering hours, and one USD 907 evaluation run. With linear decay of g first-pass points a month, the cost of waiting grows linearly. That is the classic replacement problem:

**Formula 23.2:** average monthly cost of retraining every T months = K ÷ T + V × c_fail × g × T ÷ 2, which is minimized at T\* = √(2K ÷ (V × c_fail × g)).

Here c_fail = USD 1.51, the [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) cost of one first-pass failure (a retry plus half a review).

```
Retrain cost K = $6,267; decay 0.05 first-pass points/month; c_fail $1.5114
  T* = 3.7 months; avg monthly cost at T* $3,371, at 6 months $3,765, at 12 months $5,963
  measured trigger fires after month 4 (cumulative loss $9,068)
```

[Chapter 19](19-bedrock-model-customization-costs.md) assumed a retrain every 6 months. At the decay CompanyASaaSProd is measuring, that costs USD 394 a month more than retraining at T\*. Retraining once a year would cost USD 2,592 a month more. The optimum is flat near T\*, so being a month off costs little. Being off by a factor of three costs a lot.

Decay is not linear in practice. It comes in steps: a large tenant onboards, or a tax rule changes. So CompanyASaaSProd does not retrain on a calendar. It uses a measured trigger:

**Formula 23.3:** retrain when Σ (since the last retrain) V × c_fail × (first pass at release − first pass this month) reaches K.

For linear decay, the trigger fires at the first whole month after T\* (month 4 here). For step decay, it fires soon after the step. For a model that is not decaying, it never fires. The test `test_trigger_tracks_t_star_and_ignores_noise` checks all three cases. Feed the trigger from Query 23.1's `model_success_rate` by version. That rate is measured by the validators, so the trigger costs nothing to run.

## 23.4 Canaries answer what evaluations cannot afford to

[Chapter 22](22-cost-of-experimentation-and-evaluation.md) priced an offline answer to "is the fine-tuned model's escape rate worse by 0.1 points?" at USD 141,629 in gold labels. In production the same question costs very little:

**Formula 23.4:** canary exposure per month ≤ V × canary share × Δescape × rework cost.

With 5 percent of traffic, a 0.1-point worse escape rate and USD 30 of rework per escape, exposure is at most USD 1,800 a month. ERP corrections supply the labels for free, but they arrive weeks after the invoice, so a canary of 60,000 invoices a month can answer the question within about one to two months. CompanyASaaSProd books the worst-case exposure as a cost of the version ([Section 23.2](#232-realized-roi)), so a canary that finds a problem has already been paid for.

## 23.5 Lab 23.1: Track CPSO by model version

**Status:** [`training_roi.py`](../ch23-training-roi/training_roi.py) and Query 23.1 are [TESTED-OFFLINE]. There are 5 tests; the query runs on the [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger, built on DuckDB from simulated data. Query 23.1 is [UNTESTED] on Athena.

### Prerequisites

- The [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger database: the `cost_ledger` view and the `outcomes` table, built with [`ch12-cost-ledger/run_ledger_athena.sh`](../ch12-cost-ledger/run_ledger_athena.sh).

### Least-privilege permissions

Reuse [`ch12-cost-ledger/iam-policy-lab-12-1.json`](../ch12-cost-ledger/iam-policy-lab-12-1.json). Query 23.1 reads only the ledger views and the outcome table in the same database.

### Execution

```bash
python3 -m pytest -q ch23-training-roi
python3 ch23-training-roi/training_roi.py
python3 ch23-training-roi/training_roi.py --decay 0.15        # a faster-decaying model
sed -e "s|\${review_cost}|3.00|g" ch23-training-roi/sql/23-01-cpso-by-model-version.sql > /tmp/q23.sql
aws athena start-query-execution --work-group finops --query-execution-context Database=finops_ledger \
  --query-string file:///tmp/q23.sql --query QueryExecutionId --output text
```

### Expected output

The output of Query 23.1 is [SIMULATED OUTPUT] from DuckDB on the synthetic ledger, first rows:

| model_version | week | traces | model_successes | human_reviewed | model_cost | cpso_model_plus_review | model_success_rate |
|---|---|---|---|---|---|---|---|
| k8x2examplep | 2026-10-26 | 193 | 183 | 10 | 2.28 | 0.1673 | 0.9482 |
| k8x2examplep | 2026-11-02 | 1,396 | 1,376 | 19 | 15.93 | 0.0544 | 0.9857 |
| k8x2examplep | 2026-11-09 | 1,378 | 1,357 | 20 | 15.88 | 0.0573 | 0.9848 |

The first and last weeks of a month are partial, and their small samples make CPSO noisy (0.1673 in the first row). Use whole weeks in the trigger, or a 4-week rolling window. `cpso_model_plus_review` contains model and review cost only. It is the part of CPSO that a model version changes.

### Cost exposure

One Athena query over one month of the ledger: well under USD 0.01 for CompanyASaaSProd.

### Cleanup

Delete `/tmp/q23.sql`.

## 23.6 Verification checklist

- [ ] Each model version has its own model key, so the ledger never mixes two versions.
- [ ] Realized ROI (Formula 23.1) is reported 3 and 6 months after rollout and compared with the [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) forecast.
- [ ] The retrain trigger (Formula 23.3) runs monthly on validator-measured success rates.
- [ ] K includes engineering and evaluation, not only the training run.
- [ ] Canary exposure (Formula 23.4) is booked as a cost of the version.
