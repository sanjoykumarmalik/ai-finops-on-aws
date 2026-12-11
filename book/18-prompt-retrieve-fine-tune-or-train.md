# Chapter 18. Prompt, Retrieve, Fine-Tune, or Train

> **Field decision.** Which rung of the customization ladder should this workload stand on, and how much volume must it have before the next rung pays back?

## 18.1 The ladder and what each rung buys

There are four ways to make a model better at one job. Each costs more up front than the one before, and each locks you in further:

| Rung | Up-front cost | Recurring cost | What it changes |
|---|---|---|---|
| **Prompt** (instructions, few-shot examples, prompt caching) | Hours | Tokens | Input tokens per call; some quality |
| **Retrieve** (examples or facts selected per request) | Days to weeks | Tokens, retrieval, index upkeep | Quality on long-tail inputs |
| **Fine-tune** a managed model ([Chapter 19](19-bedrock-model-customization-costs.md)) | Weeks: data curation, training, evaluation | Model storage, retraining, evaluation | Model size you can afford; prompt length |
| **Train** your own model (Chapters 20 and 21) | Months | Hosting 24/7, MLOps, retraining | Everything, including the hosting bill |

The usual claim is that fine-tuning "saves tokens." That is true. [Chapter 17](17-data-quality-as-a-cost-lever.md) showed why it is not enough. In CompanyASaaSProd's CPSO, model tokens are under 6 percent of cost. Review and escape rework are most of the rest. A rung pays back only if it lowers that total, so quality is the decision variable and token price is secondary. This chapter turns that into an investment model with a payback month, a net present value, a break-even volume, and a break-even quality rate. Chapters 19, 20 and 23 replace its assumptions with measurements.

## 18.2 The investment model

[`ch18-customization-decision/customization_payback.py`](../ch18-customization-decision/customization_payback.py) evaluates each option per submitted invoice. It uses the [Chapter 3](03-ai-unit-economics.md) formulas with each option's own token profile and quality profile. It then adds the option's fixed costs:

- **Formula 18.1:** NPV = Σ (V × (cost_P − cost_o) − fixed_o − retrain_o,m) ÷ (1 + r)^m − one-time_o, for m = 1 to H.
- **Formula 18.2:** V\* is the monthly volume at which NPV = 0. NPV is linear in volume, so V\* has a closed form.
- **Formula 18.3:** FP\* is the first-pass rate at which NPV = 0, with every other input held fixed. The model finds it by bisection.

The defaults are H = 24 months, r = 10 percent a year, and engineering at USD 120 per loaded hour [ILLUSTRATIVE]. The baseline P is Claude Haiku 4.5 with the [Chapter 17](17-data-quality-as-a-cost-lever.md) cleaning (4,610 input tokens), the verified [Chapter 14](14-document-ingestion-and-processing.md) OCR cost, and [Chapter 3](03-ai-unit-economics.md)'s quality profile.

## 18.3 CompanyASaaSProd's five options

**F, few-shot with prompt caching.** Add 3,100 tokens of worked examples to the static instructions and schema (about 1,000 tokens), and mark the prefix with a cache checkpoint. The cached prefix is read at USD 0.11 per million instead of USD 1.10 [MEASURED]. The design has one hard constraint. Claude Haiku 4.5 on Bedrock needs **at least 4,096 tokens per cache checkpoint** (Amazon Bedrock User Guide, "Prompt caching"). A 3,400-token prefix is not cached at all, and every request pays the full input price for it. The model checks this floor, and the test `test_cache_floor_makes_short_prefix_full_price` shows the cost of missing it. Query 18.1 measures it in production.

**R, retrieve vendor-specific examples.** For each invoice, retrieve two corrected past extractions from the same supplier and add them to the prompt (+1,800 uncached tokens). Retrieval embeds 1,500 tokens with Titan V2 and makes one S3 Vectors query. Both cost fractions of a cent per thousand invoices. Most of the cost is engineering (160 hours) and upkeep (8 hours a month).

**FT, fine-tuned Amazon Nova Lite.** Train on 20,000 reviewer-corrected invoices of about 7,000 tokens each, for 2 epochs. That is 280 million training tokens at USD 0.002 per thousand, or **USD 560** [MEASURED price]. Add 120 hours to curate and evaluate the data, storage at USD 1.95 a month, and a retrain every 6 months. Deploy it with on-demand custom-model deployment, which is available for Nova Lite in us-east-1 for models customized on or after 16 July 2025. The Price List bills custom-model tokens at the base model's rate: USD 0.06 per million input and USD 0.24 per million output. The prompt shrinks to 1,800 tokens, because the model has learned the instructions.

**T, train your own extractor.** This is a layout-aware document model trained on SageMaker. Training is cheap: 30 hours on ml.g6.xlarge at USD 1.127 per hour. Running it is not. Two ml.g6.xlarge endpoints for availability cost USD 1.1267 per hour each [MEASURED], plus 20 hours a month of MLOps. Its first pass (0.93) and escape rate (0.5 percent) are plausible for a first version [ILLUSTRATIVE].

## 18.4 Worked example

```bash
python3 ch18-customization-decision/customization_payback.py
```

```
Volume 1,200,000 invoices/month; horizon 24 months at 10%; engineering $120/h
option                       model $/inv   CPSO $  one-time $ fixed $/mo saving $/mo    NPV24 $ payback     V* /mo    FP*
P prompt                         0.00992   0.1721           0          0           0          0       -          -      -
F few-shot, cached               0.00918   0.1612       2,880          0      13,107    282,392       1     12,115  0.955
R retrieve vendor examples       0.01186   0.1499      19,200        960      26,486    557,265       1     80,543  0.953
FT fine-tuned Nova Lite          0.00029   0.1650      14,960        962       8,497    150,913       2    320,333  0.954
T train own extractor            0.00000   0.3010      48,034      4,045    -153,155 -3,402,349       -      never  0.995
```

**The cheapest rung that improves quality wins.** F makes the model slightly *cheaper* per invoice, because the static prefix moves to the cache. Its value, though, comes from the 0.7-point first-pass gain, which removes reviews. R costs more per invoice in tokens than P, and it is still the best option, at USD 26,486 a month. The reason is that its examples come from the same supplier and fix exactly the long-tail failures that reach reviewers.

**Fine-tuning cuts model cost 97 percent and CPSO only 4 percent.** FT's model cost falls from USD 0.0099 to USD 0.0003 per invoice. CPSO falls only from USD 0.1721 to USD 0.1650, because review and escape rework do not change. The model also shows how fragile that gain is. FP\* = 0.954 means the fine-tuned model must reach Haiku's first-pass rate, to within one tenth of a point, or it loses money. "Smaller model, same quality" is the claim to verify in [Chapter 19](19-bedrock-model-customization-costs.md)'s evaluation. Do not assume it.

**Volume decides fine-tuning.** V\* for FT is 320,333 invoices a month. CompanyASaaSProd as a whole clears it. A tenant-specific fine-tuned model for CompanyD (50,000 a month) never would:

```
$ python3 ch18-customization-decision/customization_payback.py --volume 50000
FT fine-tuned Nova Lite          0.00029   0.1835      14,960        962        -568    -46,378       -    320,333  0.985
```

At 50,000 invoices a month, the fixed monthly cost (mostly 8 engineering hours) is larger than the token saving. The break-even first pass rises to 0.985. Per-tenant models are a premium feature with a price, not a default ([Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)).

**Training your own model fails on quality, not price.** T has the lowest token cost and the worst CPSO. A 2.5-point first-pass gap doubles human cost, and a higher escape rate adds rework. Its FP\* of 0.995 is out of reach. CompanyASaaSProd will revisit T only if a measured evaluation ([Chapter 22](22-cost-of-experimentation-and-evaluation.md)) shows a trained model within half a point of the managed models. [Chapter 20](20-sagemaker-ai-training-jobs.md) prices the training work for the GL-coding classifier, which is a different case. There, a small trained model *is* the right answer, because the task is classification, not generation.

## 18.5 Field rules

1. Climb one rung at a time, and only after the cheaper rung's measured quality has stopped improving.
2. Fund the rung with the best NPV, but report its FP\*. A thin margin to FP\* means the business case is really a quality bet.
3. Compute V\* for each tenant or feature, not only for the platform. A customization that pays for the platform may lose money for every tenant below V\*.
4. Count the fixed costs that recur: retraining, evaluation, hosting and on-call. One-time training cost is rarely the number that matters. CompanyASaaSProd's FT training run is USD 560, and its engineering is USD 14,400.
5. Check the prompt cache floor before you count on caching savings, and measure the cache hit share once you ship.

## 18.6 Lab 18.1: Measure whether the prompt prefix is cached

**Status:** [`customization_payback.py`](../ch18-customization-decision/customization_payback.py) and Query 18.1 are [TESTED-OFFLINE]. There are 5 tests; the query runs on DuckDB with simulated data. Query 18.1 is [UNTESTED] on Athena.

### Prerequisites

- The [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger database, with the `bedrock_invocations_v` view over invocation logs that include text-and-metadata delivery.
- At least one feature that sends a `cachePoint` block on Converse.

### Least-privilege permissions

Use [`ch17-data-quality/iam-policy-lab-17-1.json`](../ch17-data-quality/iam-policy-lab-17-1.json) without its Bedrock statement. It grants Athena query actions in one workgroup, Glue read access to the ledger database, and S3 read access to the logs and write access to the results prefix. This lab invokes no model.

### Execution

```bash
python3 -m pytest -q ch18-customization-decision
python3 ch18-customization-decision/customization_payback.py               # Section 18.4
python3 ch18-customization-decision/customization_payback.py --volume 50000
sed "s|\${period}|2026-11|g" ch18-customization-decision/sql/18-01-prompt-cache-effectiveness.sql > /tmp/q18.sql
aws athena start-query-execution --work-group finops --query-execution-context Database=finops_ledger \
  --query-string file:///tmp/q18.sql --query QueryExecutionId --output text
aws athena get-query-results --query-execution-id <id> --output table
```

### Expected output [SIMULATED OUTPUT]

| feature | day | requests | uncached_input | cache_read | cache_write | cache_read_share | write_request_share |
|---|---|---|---|---|---|---|---|
| extraction | 2026-11-01 | 40,012 | 144,443,320 | 164,040,920 | 328,000 | 0.5312 | 0.0020 |

A `cache_read_share` of 0 on a feature that sends a cache checkpoint means one of two things. The prefix is under 4,096 tokens, or something in it changes between requests. A `write_request_share` above about 1 percent at steady traffic means the prefix is being rewritten too often. A common cause is a tenant name or date inside the "static" text.

### Cost exposure

One Athena query over one month of invocation logs: under 1 GB scanned for CompanyASaaSProd, which costs under USD 0.01.

### Cleanup

No resources are created. Delete `/tmp/q18.sql`.

## 18.7 Verification checklist

- [ ] Every customization proposal states its NPV, payback month, V\* and FP\*.
- [ ] FP\* is compared with a measured first-pass rate from an evaluation, not a vendor claim.
- [ ] V\* is checked for each tenant or feature that would get its own model.
- [ ] Recurring costs (retraining, storage, hosting, evaluation, engineering) are in the model.
- [ ] Cached prefixes meet the model's minimum tokens per checkpoint, and Query 18.1 shows a nonzero cache-read share.
