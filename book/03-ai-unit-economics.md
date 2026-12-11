# Chapter 3. AI Unit Economics: Formulas, Units, and the Cheaper-Model Trap

> **Field decision.** Is a proposed model or architecture change cheaper per *successful outcome*, not just per call, and what quality change would erase the saving?

## 3.1 Units first

Most AI cost errors are unit errors. Before any formula, fix the units.

| Quantity | Unit in this book | Note |
|---|---|---|
| Token prices | USD per token, converted from the Price List unit | The AWS Price List publishes Amazon models per **1K tokens** and AWS Marketplace models (for example, Anthropic Claude) per **1M tokens**. [`common/pricing_lookup.py`](../common/pricing_lookup.py) normalizes both. |
| Instance prices | USD per instance-hour | SageMaker AI usage types such as `USE1-Host:ml.g5.xlarge` |
| Labor | USD per hour, fully loaded | Salary, benefits, overhead, tools |
| Outcomes | count per calendar month | [Chapter 2](02-defining-successful-outcomes.md) definitions |
| Rates | fraction of submitted units | Always state the denominator |

Every rate in this chapter is a fraction of **submitted** invoices unless it says otherwise. Mixing denominators (a retry rate per attempt, a review rate per failure) is the second most common unit error.

## 3.2 The formulas

**Formula 3.1. Cost per successful outcome**

```
CPSO = C_total / S
```

where `C_total` is all attributable cost per submitted unit and `S` is the expected number of successful outcomes per submitted unit.

**Formula 3.2. Model cost of one attempt**

```
c_attempt = T_in × p_in + T_out × p_out  [+ T_cache_read × p_cache_read + T_cache_write × p_cache_write]
```

`T` are token counts per attempt; `p` are per-token prices for the model, Region, service tier, and routing (in-Region, geographic, or global) actually used. Cache terms are zero unless prompt caching is on ([Chapter 27](27-prompt-caching.md)).

**Formula 3.3. Expected model cost with one retry**

```
C_model = c_attempt + (1 − q1) × c_retry
```

`q1` is the first-pass validation rate; `c_retry` is the attempt cost with the validator's error message added to the prompt.

**Formula 3.4. Expected successes per submitted unit**

```
v  = q1 + (1 − q1) × r                       (validated by the model path)
h  = (1 − q1) × (1 − r)                       (routed to human review)
S  = v × (1 − e) + h × σ
```

`r` is the share of first-pass failures fixed by the retry, `e` is the escape rate (validated but wrong), and `σ` is the share of human-reviewed units that still meet SLA.

**Formula 3.5. Total attributable cost per submitted unit**

```
C_total = C_model + h × (m / 60) × w + v × e × R + c_doc + c_platform
```

`m` is review minutes per unit, `w` the loaded labor rate per hour, `R` the rework cost per escape, `c_doc` document processing cost, and `c_platform` the shared platform allocation.

**Formula 3.6. Break-even human-review increase for a cheaper model**

```
Δh* = (C_model,baseline − C_model,candidate) / ((m / 60) × w)
```

If the candidate model raises the human review rate by more than `Δh*` (and changes nothing else), it is more expensive per outcome. Escapes have their own break-even, `Δe* = ΔC_model / R`, and are usually even tighter.

## 3.3 Worked example: the cheaper-model trap

CompanyASaaSProd's extraction step currently uses Claude Haiku 4.5 on Amazon Bedrock through the US geographic cross-Region inference profile. An engineer proposes moving to Amazon Nova Micro or Amazon Nova Lite, citing a per-call cost reduction of more than 95 percent. The proposal is correct about the per-call price. Here is why it is wrong about the business.

### Prices [MEASURED]

AWS Price List Bulk API, index publication date 2026-12-10T02:11:06Z, Region `us-east-1`, on-demand, Standard tier. Snapshot: [`common/pricing/prices-us-east-1-2026-12-10.json`](../common/pricing/prices-us-east-1-2026-12-10.json).

| Model | Price List offer and usage type | Input, USD per 1M tokens | Output, USD per 1M tokens |
|---|---|---|---|
| Claude Haiku 4.5 (Regional rate) | `AmazonBedrockFoundationModels`, `USE1-MP:USE1_InputTokenCount-Units` / `...OutputTokenCount-Units` | 1.10 | 5.50 |
| Claude Haiku 4.5 (Global rate, for reference) | `..._Global-Units` | 1.00 | 5.00 |
| Amazon Nova Lite | `AmazonBedrock`, `USE1-NovaLite-input-tokens` / `-output-tokens` | 0.06 | 0.24 |
| Amazon Nova Micro | `AmazonBedrock`, `USE1-NovaMicro-input-tokens` / `-output-tokens` | 0.035 | 0.14 |

On `bedrock-runtime`, Claude Haiku 4.5 requires a geographic or global inference profile (for example `us.anthropic.claude-haiku-4-5-20251001-v1:0`); the bare model ID is not supported for on-demand throughput (Amazon Bedrock model card for Claude Haiku 4.5, retrieved 2026-12-10). This book prices the US geographic profile at the Price List's "Regional" rate and the global profile at the "Global" rate. [Chapter 29](29-cross-region-inference-and-region-economics.md) verifies that mapping against CUR line items and covers the data-residency trade-off of the cheaper global profile.

### Workload assumptions [ILLUSTRATIVE]

From [`common/companyasaasprod_assumptions.yaml`](../common/companyasaasprod_assumptions.yaml):

| Parameter | Haiku 4.5 | Nova Lite | Nova Micro |
|---|---|---|---|
| Input tokens per attempt `T_in` | 6,000 | 6,000 | 6,000 |
| Output tokens per attempt `T_out` | 800 | 800 | 800 |
| Extra input tokens on retry | 400 | 400 | 400 |
| First-pass validation rate `q1` | 95.5% | 91.0% | 86.0% |
| Retry fix rate `r` | 50% | 40% | 35% |
| Escape rate `e` | 0.3% | 0.7% | 1.2% |
| Review minutes `m`, labor rate `w` | 4 min, USD 45/h | same | same |
| Rework per escape `R` | USD 30 | same | same |
| `c_doc` + `c_platform` | USD 0.014 | same | same |
| Monthly submitted invoices | 1,200,000 | same | same |

The token counts are the same for all three models only for simplicity. Different tokenizers produce different counts for the same text; Lab 3.2 measures them.

### Hand calculation for Haiku 4.5

```
c_attempt = 6,000 × 1.10e-6 + 800 × 5.50e-6           = 0.0066 + 0.0044 = USD 0.011000
c_retry   = 6,400 × 1.10e-6 + 800 × 5.50e-6           = USD 0.011440
C_model   = 0.011000 + 0.045 × 0.011440               = USD 0.011515
h         = 0.045 × 0.5                               = 0.0225
v         = 0.955 + 0.0225                            = 0.9775
human     = 0.0225 × (4/60) × 45                      = USD 0.0675
rework    = 0.9775 × 0.003 × 30                       = USD 0.0880
C_total   = 0.011515 + 0.0675 + 0.0880 + 0.014        = USD 0.1810
S         = 0.9775 × 0.997 + 0.0225 × 0.97            = 0.9964
CPSO      = 0.1810 / 0.9964                           = USD 0.1816
```

### Calculator output [TESTED-OFFLINE; values ILLUSTRATIVE]

```
$ python3 ch03-unit-economics/cpso_calculator.py
Pricing: us-east-1, AWS Price List index published 2026-12-10T02:11:06Z, retrieved 2026-12-10T05:35:20Z
Volume: 1,200,000 submitted invoices/month   [ILLUSTRATIVE quality assumptions]

model               $/attempt   model $  human%  human $ rework $ success%   CPSO $ model%CPSO   monthly $
----------------------------------------------------------------------------------------------------------
claude-haiku-4-5     0.011000   0.01151   2.25%   0.0675   0.0880   99.64%   0.1816       6.4%     217,188
nova-lite            0.000552   0.00060   5.40%   0.1620   0.1987   99.18%   0.3784       0.2%     450,317
nova-micro           0.000322   0.00037   9.10%   0.2730   0.3272   98.64%   0.6231       0.1%     737,531

nova-lite vs claude-haiku-4-5: model cost 5.2% of baseline; breakeven extra human-review rate 0.36 pp; assumed 3.15 pp; CPSO change +108.3%
nova-micro vs claude-haiku-4-5: model cost 3.2% of baseline; breakeven extra human-review rate 0.37 pp; assumed 6.85 pp; CPSO change +243.0%
```

### Reading the result

1. **Model cost is 6.4 percent of CPSO** for the current design. Even eliminating it entirely could reduce CPSO by at most 6.4 percent. Any change that moves the other 93.6 percent by more than that, in the wrong direction, loses money.
2. **The break-even is about one-third of a percentage point.** Nova Lite saves USD 0.0109 per invoice in model cost. One human review costs USD 3.00. So if Nova Lite sends more than 0.36 percent of additional invoices to reviewers, it is more expensive per outcome. The escape break-even is tighter still: 0.0109 / 30 ≈ 0.036 percentage points.
3. **The monthly bill moves the wrong way for the AWS view.** The AWS invoice for extraction would fall from about USD 13,800 to about USD 720 a month with Nova Lite. The total cost of producing posted invoices would more than double. A team that watches only the AWS bill would report a 95 percent saving while the business lost more than USD 230,000 a month under these assumptions.

### When the cheaper model wins

The result is a property of the assumptions, not of the models. Rerun with Nova Lite quality close to Haiku's:

```
$ python3 ch03-unit-economics/cpso_calculator.py \
    --set nova-lite.first_pass=0.95 --set nova-lite.retry_pass=0.5 --set nova-lite.escape_rate=0.003
...
nova-lite vs claude-haiku-4-5: ... breakeven extra human-review rate 0.36 pp; assumed 0.25 pp; CPSO change -2.0%
```

With first-pass validation at 95.0 percent (0.5 points below Haiku) and equal retry and escape rates, Nova Lite reduces CPSO by 2 percent. With first-pass validation at 95.5 percent but a 40 percent retry fix rate, it *raises* CPSO by 1.2 percent. The margin in either direction is small compared with the measurement error of a typical offline evaluation. That is the practical lesson: **for workloads where human handling is expensive, a model swap is a quality decision first and a price decision second.** [Chapter 25](25-model-selection-and-routing.md) shows how routing (cheap model first, escalate on low confidence) can capture part of the saving without paying the full quality penalty, and [Chapter 43](43-evaluation-economics.md) shows how large an evaluation set must be to detect a 0.36-point difference.

## 3.4 Sensitivity: where to spend engineering effort

Ranking the inputs by their effect on Haiku's CPSO (one-at-a-time, ±20 percent change in each input) gives a rough priority list for engineering effort [ILLUSTRATIVE, derived from the formulas]:

| Input | Effect of 20% improvement on CPSO | Lever chapters |
|---|---|---|
| Rework cost or escape rate | −9.7% | 2, 40, 43 |
| Human review rate or minutes | −7.4% | 25, 26 |
| Model cost (any combination of tokens and price) | −1.3% | 24 to 29 |
| Document processing and platform share | −1.5% | 14, 44 |

For CompanyASaaSProd, a 20 percent improvement in escapes or in review time is each worth six to seven times as much as the same improvement in token cost. That ranking is specific to a workload with expensive human handling. A consumer chat product with no human in the loop and a free retry button has a very different ranking, which is why every team must compute its own.

## 3.5 Lab 3.1: Run the CPSO calculator

**Status:** [TESTED-OFFLINE]. No AWS account needed.

**Prerequisites.** Python 3.11+, `pyyaml`, `pytest`.

**Setup.**

```bash
cd ai-finops-on-aws
pip install pyyaml pytest
python3 -m pytest -q ch03-unit-economics    # 4 tests, including the hand calculations above
```

**Least-privilege permissions.** None. The calculator reads local files only.

**Execution.**

```bash
python3 ch03-unit-economics/cpso_calculator.py
python3 ch03-unit-economics/cpso_calculator.py --json > cpso.json
python3 ch03-unit-economics/cpso_calculator.py --set nova-micro.first_pass=0.93
```

To refresh prices, rerun the [Chapter 6](06-pricing-data-you-can-reproduce.md) snapshot script and point `meta.pricing_snapshot` in the assumptions file at the new file.

**Expected output.** The table in [Section 3.3](#33-worked-example-the-cheaper-model-trap). If your numbers differ, check that you are using the 2026-12-10 snapshot.

**Cost exposure.** None.

**Cleanup.** None.

## 3.6 Lab 3.2: Measure cost per attempt on your own documents

**Status:** [UNTESTED] against a live account. Request and response shapes checked against the botocore 1.44.22 service model for `bedrock-runtime` (Converse: `usage.inputTokens`, `usage.outputTokens`, `usage.cacheReadInputTokens`, `usage.cacheWriteInputTokens`, `metrics.latencyMs`, `requestMetadata`).

### Prerequisites

- Model access to the candidate models in `us-east-1`. List callable inference profiles with `aws bedrock list-inference-profiles --region us-east-1`.
- 30 to 100 representative invoice OCR text files in `./samples/*.txt`. **Use synthetic or properly authorized documents.** Prompts are not logged by this script, but if your account has model invocation logging with text delivery enabled ([Chapter 10](10-attributing-bedrock-usage.md)), prompts and outputs are stored in your log destination.

### Least-privilege permissions

[`ch03-unit-economics/iam-policy-lab-3-2.json`](../ch03-unit-economics/iam-policy-lab-3-2.json) allows `bedrock:InvokeModel` only on the specific inference profiles and the foundation models they route to. Cross-Region inference profiles require permission on both the profile and the underlying foundation model in each destination Region; the wildcard Region in the model ARN covers that.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "InvokeCandidateProfiles",
      "Effect": "Allow",
      "Action": "bedrock:InvokeModel",
      "Resource": [
        "arn:aws:bedrock:us-east-1:ACCOUNT_ID:inference-profile/us.anthropic.claude-haiku-4-5-20251001-v1:0",
        "arn:aws:bedrock:us-east-1:ACCOUNT_ID:inference-profile/us.amazon.nova-micro-v1:0",
        "arn:aws:bedrock:us-east-1:ACCOUNT_ID:inference-profile/us.amazon.nova-lite-v1:0"
      ]
    },
    {
      "Sid": "InvokeUnderlyingModelsViaProfiles",
      "Effect": "Allow",
      "Action": "bedrock:InvokeModel",
      "Resource": [
        "arn:aws:bedrock:*::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0",
        "arn:aws:bedrock:*::foundation-model/amazon.nova-micro-v1:0",
        "arn:aws:bedrock:*::foundation-model/amazon.nova-lite-v1:0"
      ]
    }
  ]
}
```

The Converse API is authorized with the `bedrock:InvokeModel` action.

### Execution

```bash
python3 ch03-unit-economics/measure_attempt_cost.py \
  --samples ./samples --out measured.csv \
  --model claude-haiku-4-5=us.anthropic.claude-haiku-4-5-20251001-v1:0 \
  --model nova-lite=us.amazon.nova-lite-v1:0 \
  --model nova-micro=us.amazon.nova-micro-v1:0
```

### Expected output [SIMULATED OUTPUT]

```
Pricing: us-east-1, AWS Price List index published 2026-12-10T02:11:06Z, retrieved 2026-12-10T05:35:20Z
claude-haiku-4-5   n=50   in=   5874 out=   742 $/attempt=0.010543 p95_ms=6210 truncated=0
nova-lite          n=50   in=   5532 out=   803 $/attempt=0.000525 p95_ms=3880 truncated=0
nova-micro         n=50   in=   5532 out=   811 $/attempt=0.000307 p95_ms=2650 truncated=1
```

Copy the measured means into `extraction.input_tokens` and `output_tokens` (per model if they differ materially) and change the label on those values from illustrative to measured. Run your validator over the JSON outputs to measure `first_pass` and `retry_pass`; the escape rate needs the double-keyed sample described in Chapter 2.

### Cost exposure

Per 100 documents across three models, at the token profile above: about 100 × (0.0110 + 0.00055 + 0.00032) ≈ USD 1.19. There are no standing resources.

### Cleanup

Delete `measured.csv` and the samples if they contain real data. Nothing to delete in AWS.

## 3.7 Verification checklist

- [ ] Every price used carries its offer code, usage type, Region, and Price List date.
- [ ] Token prices are normalized to USD per token from both 1K and 1M Price List units.
- [ ] Every rate states its denominator (submitted units).
- [ ] CPSO includes human review, rework from escapes, document processing, and platform share.
- [ ] Any model-swap proposal states `Δh*` and `Δe*` and the measured change in each.
- [ ] Token profiles are measured per model (Lab 3.2), not assumed equal.
- [ ] Assumption values are labeled illustrative until replaced with measurements.
