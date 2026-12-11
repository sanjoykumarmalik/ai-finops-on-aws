# Chapter 54. The Unit-Economics Worksheet

> **Field decision.** What does one successful outcome cost us, line by line, and which line moves it most?

## 54.1 One page for the whole book

Every chapter changed one or two lines of CompanyASaaSProd's cost. This chapter puts all the lines on one page: the unit-economics worksheet. It comes in two forms that give the same numbers:

- [`worksheet.py`](../ch54-worksheet/worksheet.py), which computes it and accepts your own inputs from a YAML file;
- [`companyasaasprod-worksheet.xlsx`](../ch54-worksheet/companyasaasprod-worksheet.xlsx), a spreadsheet whose cells are live formulas over an Inputs sheet, for people who work in spreadsheets.

Every input carries its unit, its label ([MEASURED] prices or [ILLUSTRATIVE] rates) and the chapter it came from. The last section of this chapter indexes every numbered formula in the book, with the repository file that implements it.

## 54.2 The worksheet

Formula 1.1 in full, with Formula 3.5's terms, one row per feature:

```
CPSO = (model + other AI + platform share + reviews + rework + human exception handling) ÷ successful outcomes
```

```bash
python3 ch54-worksheet/worksheet.py --xlsx companyasaasprod-worksheet.xlsx
```

```
CompanyASaaSProd unit-economics worksheet, November, USD per month [labels per input in INPUTS]
  feature        model   other AI  platform   reviews    rework  human exc.     total   successes     CPSO
  extraction    22,624      2,694       629    17,640    61,200           0   104,787   1,197,960   0.0875
  assistant        330          0       412         0         0           0       742     154,800   0.0048
  agent          1,627          0       398         0         0     216,123   218,148      54,000   4.0398

  COGS USD 323,677; revenue USD 1,187,500; gross margin 72.7%; AI (model + other AI + platform) 8.9% of COGS

CPSO path through the book:
  extraction                   Ch 3 baseline (Haiku 4.5) 0.1737 -> Ch 17 data quality 0.1369 -> Ch 25 routing D 0.0903
  assistant (per 1K answers)   Ch 38 baseline 6.98 -> Ch 39 S3 Vectors 4.73 -> Ch 40 retrieval 2.13
  agent                        Ch 41 agent for all 4.53 -> Ch 41 workflow-then-agent 4.04
```

(Columns condensed for print.)

The worksheet reconciles to the chapters it summarizes:

- **Total COGS** equals [Chapter 50](50-chargeback-and-pricing-ai-features.md)'s tenant COGS, USD 323,677, summed by feature instead of by tenant.
- **The agent's CPSO** of USD 4.04 is [Chapter 41](41-the-cost-anatomy-of-agents.md)'s.
- **The assistant's model cost** per thousand answers is [Chapter 40](40-retrieval-quality-versus-cost.md)'s USD 2.13. The worksheet adds its share of the platform, which brings it to USD 4.79.
- **Extraction's CPSO** of USD 0.0875 is below [Chapter 25](25-model-selection-and-routing.md)'s USD 0.0903. [Chapter 25](25-model-selection-and-routing.md) used [Chapter 3](03-ai-unit-economics.md)'s placeholder platform share of USD 0.004 per invoice, and [Chapter 44](44-allocating-shared-platform-costs.md) measured USD 0.00052.

## 54.3 Which line moves it most

Read the worksheet across, not down.

- **Extraction:** rework is the largest line, USD 61,200 a month at an escape rate of 0.17 percent. Model cost is a third of that. A 10 percent cut in escapes is worth USD 6,120 a month. A 10 percent cut in tokens is worth USD 2,262.
- **Agent:** 99 percent of its cost is the people who handle the exceptions it does not resolve and the mistakes it makes. Its model cost could double and nobody would see it in the CPSO. Its resolution rate could drop by 5 percent and everyone would.
- **Assistant:** the shared platform costs more than the model does. The assistant's next saving is in [Chapter 44](44-allocating-shared-platform-costs.md)'s pool, not in its prompts.

This was [Chapter 3](03-ai-unit-economics.md)'s sensitivity finding at the start of the book: for CompanyASaaSProd, escapes and review time are each worth six to seven times as much as the same improvement in token cost. Fifty chapters later it still holds. AI is 8.9 percent of COGS. The AI's job is to shrink the other 91 percent, and the worksheet is how you check that it does.

## 54.4 Filling it in for your workload

1. **Run Query 54.1** (Lab 54.1) for a closed month. It returns the measured inputs: model cost per feature from the ledger, unattributed cost, and successful outcomes per feature.
2. **Fill in what AWS does not hold:**
   - review and escape rates, from your queues and audits;
   - labor and rework costs, from finance;
   - revenue, from billing.

   Keep each one's label: [MEASURED] once it comes from a system of record, [ILLUSTRATIVE] until then.
3. **Run `worksheet.py --inputs your.yaml --xlsx your.xlsx`.** Rows you do not have, such as an agent, are zero.
4. **Check the reconciliation:** total COGS by feature should equal Query 50.1's COGS by tenant. If it does not, an input is in one view and not the other.
5. **Revisit it monthly.** [Chapter 51](51-finops-governance-for-ai.md)'s review cadence lists it under the monthly FinOps review.

## 54.5 The decision

The answer to the field decision: **one successful outcome costs the sum of every line on the worksheet divided by the successes, and the line that moves it most is almost never the one people look at first.** For CompanyASaaSProd, it is rework in extraction and human handling in the agent. Put the worksheet in front of every cost decision. A change that moves a small line a lot is worth less than a change that moves the largest line a little.

## 54.6 Lab 54.1: Fill the worksheet from your account

### Prerequisites

- The [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger and the outcomes table in Athena (`companyasaasprod_finops` database, `finops` workgroup).
- Python 3.11+, boto3, PyYAML and openpyxl. LibreOffice is optional, to recalculate the spreadsheet offline.

### Least-privilege permissions

[`ch54-worksheet/iam-policy-lab-54-1.json`](../ch54-worksheet/iam-policy-lab-54-1.json) allows:

- running queries in the `finops` workgroup;
- reading the Glue tables of `companyasaasprod_finops`;
- reading and writing the FinOps bucket (source data and query results).

### Execution

```python
import boto3, sqltest, worksheet_inputs as wi
sql = sqltest.render("ch54-worksheet/sql/54-01-worksheet-inputs.sql", ledger_table="cost_ledger",
                     outcomes_table="outcomes", month_start="2026-11-01")
print(wi.from_athena(boto3.client("athena"), sql, "finops", "measured.yaml"))
```

```bash
python3 ch54-worksheet/worksheet.py --inputs measured.yaml --xlsx november-worksheet.xlsx
```

Status: [TESTED-OFFLINE] with botocore Stubber and DuckDB; [UNTESTED] against AWS. The spreadsheet's formulas are recalculated with LibreOffice in the test and match the Python results.

### Expected output [SIMULATED OUTPUT]

```
{'agent_ai': 1702.1, 'exceptions_resolved': 53880, 'extraction_model': 22410.55, 'extraction_successes': 1196002, ...}
```

### Cost exposure

Athena scans one month of the ledger and outcomes: well under USD 0.10 at CompanyASaaSProd's volume.

### Cleanup

None.

## 54.7 Verification checklist

- [ ] Every feature's CPSO includes all of Formula 3.5's lines, not only AI cost.
- [ ] Every input has a unit, a label and a source; [ILLUSTRATIVE] inputs have an owner who will replace them.
- [ ] The worksheet's total reconciles to Query 50.1's COGS.
- [ ] The largest line per feature is named, and the next cost decision targets it.
- [ ] The worksheet is rerun every month from Query 54.1.

## 54.8 Formula index

Every numbered formula in the book, with the line that defines or names it and the repository files that implement it. [`build_formula_index.py`](../ch54-worksheet/build_formula_index.py) regenerates this table and [`formulas.csv`](../ch54-worksheet/formulas.csv) from the manuscript. Formulas without a file are applied by hand in their chapter.

<!-- FORMULA INDEX: generated by build_formula_index.py; do not edit by hand -->

| Formula | Chapter | Definition | Implemented in |
|---|---|---|---|
| 1.1 | 1 | Cost per successful outcome (CPSO) | by hand |
| 2.1 | 2 | Provisional and final success counts | by hand |
| 3.1 | 3 | Cost per successful outcome | [`ch03-unit-economics/cpso_calculator.py`](../ch03-unit-economics/cpso_calculator.py) |
| 3.2 | 3 | Model cost of one attempt | [`ch03-unit-economics/cpso_calculator.py`](../ch03-unit-economics/cpso_calculator.py) |
| 3.3 | 3 | Expected model cost with one retry | by hand |
| 3.4 | 3 | Expected successes per submitted unit | [`ch03-unit-economics/cpso_calculator.py`](../ch03-unit-economics/cpso_calculator.py) |
| 3.5 | 3 | Total attributable cost per submitted unit | by hand |
| 3.6 | 3 | Break-even human-review increase for a cheaper model | [`ch03-unit-economics/cpso_calculator.py`](../ch03-unit-economics/cpso_calculator.py) |
| 8.1 | 8 | Reserved TPM at peak | by hand |
| 12.1 | 12 | effective rate            r_c = C_c / B_c | by hand |
| 12.2 | 12 | token coverage            k_c = L_c / B_c | by hand |
| 12.3 | 12 | direct cost of trace t    d_t,c = tokens_t,c × r_c | by hand |
| 12.4 | 12 | residual                  R_c = C_c − L_c × r_c          (cost of billed tokens with no log) | by hand |
| 12.5 | 12 | residual share of trace t s_t,c = R_c × tokens_t,c / L_c   if k_c ≥ threshold, else 0 | by hand |
| 12.6 | 12 | unattributed              U_c = C_c if L_c = 0; R_c if k_c < threshold; else 0 | by hand |
| 12.7 | 12 | invariant                 Σ_t (d + s) + Σ_c U_c = Σ_c C_c = Bedrock usage cost | by hand |
| 13.1 | 13 | unit weights        GPU 9;  vCPU 0.9;  GiB memory 0.1     (no accelerator: vCPU 9, GiB 1) | by hand |
| 13.2 | 13 | rate_r              = instance_hourly_cost × w_r / Σ_r (w_r × capacity_r) | by hand |
| 13.3 | 13 | allocated_r,pod     = requested_r          (accelerated instances: "Resource requests" only) | by hand |
| 13.4 | 13 | split_cost_pod      = Σ_r allocated_r,pod × rate_r | by hand |
| 13.5 | 13 | unused_r            = max(capacity_r − Σ_pods allocated_r, 0) | by hand |
| 13.6 | 13 | unused_cost_pod     = Σ_r unused_r × rate_r × allocated_r,pod / Σ_pods allocated_r | by hand |
| 14.1 | 14 | OCR cost/month = Σ_tiers pages_in_tier × rate_tier | by hand |
| 14.2 | 14 | per invoice    = 2,538 / 1,200,000 = USD 0.002115 | by hand |
| 15.1 | 15 | payback of a transition (months) = per-object transition fee / per-object monthly saving | by hand |
| 15.2 | 15 | Intelligent-Tiering monitoring per object-month  USD 0.0000025 | by hand |
| 16.1 | 16 | monthly value = questions × Δsuccess × value per answer | by hand |
| 16.2 | 16 | break-even Δsuccess (percentage points) = one-time cost / (questions × months × value per answer) × 100 | by hand |
| 17.1 | 17 | net saving = avoided downstream cost − cost of the step − quality cost | [`ch17-data-quality/dq_roi.py`](../ch17-data-quality/dq_roi.py) |
| 17.2 | 17 | ROI = net saving ÷ cost of the step | [`ch17-data-quality/dq_roi.py`](../ch17-data-quality/dq_roi.py) |
| 17.3 | 17 | CPSO after = (monthly cost − Σ net savings of adopted steps) ÷ successful outcomes | [`ch17-data-quality/dq_roi.py`](../ch17-data-quality/dq_roi.py) |
| 18.1 | 18 | NPV = Σ (V × (cost_P − cost_o) − fixed_o − retrain_o,m) ÷ (1 + r)^m − one-time_o, for m = 1 to H | [`ch18-customization-decision/customization_payback.py`](../ch18-customization-decision/customization_payback.py) |
| 18.2 | 18 | V\ is the monthly volume at which NPV = 0. NPV is linear in volume, so V\ has a closed form | [`ch18-customization-decision/customization_payback.py`](../ch18-customization-decision/customization_payback.py) |
| 18.3 | 18 | FP\ is the first-pass rate at which NPV = 0, with every other input held fixed. The model finds it by bisection | [`ch18-customization-decision/customization_payback.py`](../ch18-customization-decision/customization_payback.py) |
| 19.1 | 19 | training cost = records × average tokens per record × epochs × price per 1K tokens ÷ 1,000 | [`ch19-bedrock-customization/bedrock_customization_cost.py`](../ch19-bedrock-customization/bedrock_customization_cost.py) |
| 20.1 | 20 | compute cost = BillableTimeInSeconds ÷ 3,600 × InstanceCount × hourly price | [`ch20-sagemaker-training/job_cost.py`](../ch20-sagemaker-training/job_cost.py) |
| 20.2 | 20 | Spot saving % = (1 − BillableTimeInSeconds ÷ TrainingTimeInSeconds) × 100 | [`ch20-sagemaker-training/job_cost.py`](../ch20-sagemaker-training/job_cost.py), [`ch20-sagemaker-training/spot_planner.py`](../ch20-sagemaker-training/spot_planner.py) |
| 20.3 | 20 | Interruptions arrive at a rate λ per instance per running hour, and any one instance interrupts the whole job. Each interruption costs the work done since the l | [`ch20-sagemaker-training/spot_planner.py`](../ch20-sagemaker-training/spot_planner.py) |
| 20.5 | 20 | make a job Spot-safe only if annual on-demand training spend × Spot discount > engineering cost to add checkpoint and resume, test it, and support it | by hand |
| 21.0 | 21 | training FLOPs ≈ 6 × parameters × tokens. Node-hours = FLOPs ÷ (GPUs per node × peak FLOP/s × MFU) ÷ 3,600 | [`ch21-training-capacity/capacity_risk.py`](../ch21-training-capacity/capacity_risk.py) |
| 21.1 | 21 | H = (N ÷ k) × X + failures × restart time, where X ~ lognormal(0, σ) | [`ch21-training-capacity/capacity_risk.py`](../ch21-training-capacity/capacity_risk.py) |
| 21.2 | 21 | expected cost(D) = block fee(D) + E[hours past the block] × k × overflow rate | [`ch21-training-capacity/capacity_risk.py`](../ch21-training-capacity/capacity_risk.py) |
| 21.3 | 21 | P(H ≤ B\) = (overflow rate − block rate) ÷ overflow rate | [`ch21-training-capacity/capacity_risk.py`](../ch21-training-capacity/capacity_risk.py) |
| 22.1 | 22 | unpaired, two arms n per arm = (z₁₋α/₂ √(2p̄q̄) + z₁₋β √(p_A q_A + p_B q_B))² ÷ d² | [`ch22-experimentation/eval_budget.py`](../ch22-experimentation/eval_budget.py) |
| 22.2 | 22 | paired, McNemar n = (z₁₋α/₂ √p_d + z₁₋β √(p_d − d²))² ÷ d², where p_d is the share of invoices on which the two models disagree (one passes, the other fails) | [`ch22-experimentation/eval_budget.py`](../ch22-experimentation/eval_budget.py) |
| 22.3 | 22 | run cost = n × (candidate cost + baseline cost per invoice) + new gold labels × label cost + engineering hours × rate | [`ch22-experimentation/eval_budget.py`](../ch22-experimentation/eval_budget.py) |
| 22.4 | 22 | evaluation cap = share × decision NPV (CompanyASaaSProd uses 2 percent of the [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) 24-month NPV). If one adequately powered run costs more than the cap, the que | [`ch22-experimentation/eval_budget.py`](../ch22-experimentation/eval_budget.py) |
| 23.1 | 23 | gain = Σ over live months of (CPSO before − CPSO of the version) × successful outcomes. ROI = (gain − cost) ÷ cost, where cost = training + evaluation + storage | [`ch23-training-roi/training_roi.py`](../ch23-training-roi/training_roi.py) |
| 23.2 | 23 | average monthly cost of retraining every T months = K ÷ T + V × c_fail × g × T ÷ 2, which is minimized at T\ = √(2K ÷ (V × c_fail × g)) | [`ch23-training-roi/training_roi.py`](../ch23-training-roi/training_roi.py) |
| 23.3 | 23 | retrain when Σ (since the last retrain) V × c_fail × (first pass at release − first pass this month) reaches K | [`ch23-training-roi/training_roi.py`](../ch23-training-roi/training_roi.py) |
| 23.4 | 23 | canary exposure per month ≤ V × canary share × Δescape × rework cost | [`ch23-training-roi/training_roi.py`](../ch23-training-roi/training_roi.py) |
| 24.1 | 24 | A reservation of L input TPM costs L ÷ 1,000 × r per hour. Used fully for that hour, the same capacity would have cost L × 60 × p on demand. The reservation is  | [`ch24-bedrock-tiers/tier_planner.py`](../ch24-bedrock-tiers/tier_planner.py) |
| 24.2 | 24 | cost_f = H × r × (tokens_f ÷ capacity), and idle = H × r − Σ cost_f | by hand |
| 25.0 | 25 | attempt(m) = input × f_m × p_in + (output × f_m + thinking_m) × p_out | by hand |
| 25.1 | 25 | a model that saves Δc per invoice in model cost stays ahead only while | [`ch25-model-routing/routing_cpso.py`](../ch25-model-routing/routing_cpso.py) |
| 25.2 | 25 | a router that charges F per request and moves a share s of requests from a model costing c_hi to one costing c_lo pays for itself only when | [`ch25-model-routing/routing_cpso.py`](../ch25-model-routing/routing_cpso.py) |
| 26.1 | 26 | monthly value = attempts × (Δ input × p_in + Δ output × p_out) | [`ch26-token-budgets/token_budget.py`](../ch26-token-budgets/token_budget.py) |
| 26.2 | 26 | follows. Under a quota of Q TPM, the requests per minute you can start are at most Q ÷ (input + maxTokens). The requests per minute you can sustain are at most  | [`ch26-token-budgets/token_budget.py`](../ch26-token-budgets/token_budget.py) |
| 26.3 | 26 | sets maxTokens: take the smallest K such that the measured share of outputs longer than K is at or below the truncation rate you accept. Multiply by a headroom  | [`ch26-token-budgets/extraction_request.py`](../ch26-token-budgets/extraction_request.py), [`ch26-token-budgets/token_budget.py`](../ch26-token-budgets/token_budget.py) |
| 27.1 | 27 | gives the expected cost per request of a P-token prefix | [`ch27-prompt-caching/cache_planner.py`](../ch27-prompt-caching/cache_planner.py) |
| 27.2 | 27 | gives the break-even hit rate | [`ch27-prompt-caching/cache_planner.py`](../ch27-prompt-caching/cache_planner.py) |
| 28.1 | 28 | with N records, a share f still unfinished at the fallback time, and per-record costs c_batch and c_on-demand | [`ch28-batch-inference/batch_planner.py`](../ch28-batch-inference/batch_planner.py) |
| 28.2 | 28 | for a record with a P-token cacheable prefix, D document tokens and O output tokens | [`ch28-batch-inference/batch_planner.py`](../ch28-batch-inference/batch_planner.py) |
| 29.1 | 29 | saving of global = attempts × (geographic attempt cost − global attempt cost) | [`ch29-cross-region/region_planner.py`](../ch29-cross-region/region_planner.py) |
| 29.2 | 29 | net saving = Formula 29.1 − extra cache-write cost if global routing lowers the tenant's cache affinity | [`ch29-cross-region/region_planner.py`](../ch29-cross-region/region_planner.py) |
| 30.1 | 30 | cost per request = Σ over policies of units(text) × price(policy), where units(text) = ⌈characters ÷ 1,000⌉ | [`ch30-guardrails/guardrail_cost.py`](../ch30-guardrails/guardrail_cost.py) |
| 30.2 | 30 | a check pays when p × L × d is greater than its cost per request, where | [`ch30-guardrails/guardrail_cost.py`](../ch30-guardrails/guardrail_cost.py) |
| 31.1 | 31 | serverless is cheaper than an always-on fleet costing F per month while monthly requests stay below | [`ch31-sagemaker-inference/inference_options.py`](../ch31-sagemaker-inference/inference_options.py) |
| 32.1 | 32 | attributing an IC endpoint | [`ch32-inference-components/tenant_hosting.py`](../ch32-inference-components/tenant_hosting.py) |
| 32.2 | 32 | attributing an MME | [`ch32-inference-components/sql/32-01-mme-cost-by-tenant.sql`](../ch32-inference-components/sql/32-01-mme-cost-by-tenant.sql) |
| 33.1 | 33 | the managed metric | [`ch33-gpu-utilization/gpu_util.py`](../ch33-gpu-utilization/gpu_util.py), [`ch33-gpu-utilization/sql/33-01-gpu-cost-per-unit.sql`](../ch33-gpu-utilization/sql/33-01-gpu-cost-per-unit.sql) |
| 33.2 | 33 | the diagnostic gates Look at the metrics in this order and stop at the first that fails | [`ch33-gpu-utilization/gpu_util.py`](../ch33-gpu-utilization/gpu_util.py) |
| 35.2 | 35 | when scale to zero pays | [`ch35-autoscaling/min_capacity.py`](../ch35-autoscaling/min_capacity.py) |
| 36.1 | 36 | the commitment level An extra dollar of on-demand-equivalent commitment costs (1 − d) every hour and saves a full dollar only in the hours when usage reaches it | [`ch36-commitments/commitments.py`](../ch36-commitments/commitments.py), [`ch36-commitments/sp_recommendation.py`](../ch36-commitments/sp_recommendation.py) |
| 36.2 | 36 | lock-in: net saving (Compute SP)   = monthly saving × term months           (as long as other eligible usage ≥ the commitment) | [`ch36-commitments/commitments.py`](../ch36-commitments/commitments.py) |
| 37.1 | 37 | the break-even volume | [`ch37-self-host-breakeven/breakeven.py`](../ch37-self-host-breakeven/breakeven.py) |
| 38.1 | 38 | cost per answered question = Σ stage cost per month / answered questions per month | [`ch38-rag-anatomy/rag_anatomy.py`](../ch38-rag-anatomy/rag_anatomy.py), [`ch38-rag-anatomy/sql/38-01-rag-cost-by-stage.sql`](../ch38-rag-anatomy/sql/38-01-rag-cost-by-stage.sql) |
| 39.1 | 39 | monthly store cost = fixed(corpus) + per_query(corpus) × queries | [`ch39-vector-stores/vector_stores.py`](../ch39-vector-stores/vector_stores.py) |
| 39.2 | 39 | S3 Vectors + Rerank 3.5 beats the managed knowledge base below a rerank share of 74.6% | [`ch39-vector-stores/vector_stores.py`](../ch39-vector-stores/vector_stores.py) |
| 40.1 | 40 | cost per question = store query + question embedding + rerank share × rerank price | [`ch40-retrieval-tuning/retrieval_tuning.py`](../ch40-retrieval-tuning/retrieval_tuning.py) |
| 41.1 | 41 | one task: For a task of n model turns, turn i = 1 … n | [`ch41-agent-anatomy/agent_anatomy.py`](../ch41-agent-anatomy/agent_anatomy.py), [`ch41-agent-anatomy/agent_session_cost.py`](../ch41-agent-anatomy/agent_session_cost.py) |
| 41.2 | 41 | agent or workflow, per category | [`ch41-agent-anatomy/agent_anatomy.py`](../ch41-agent-anatomy/agent_anatomy.py) |
| 42.1 | 42 | the cap that minimizes total cost | [`ch42-agent-controls/agent_controls.py`](../ch42-agent-controls/agent_controls.py) |
| 42.2 | 42 | the maximum spend per task | [`ch42-agent-controls/agent_controls.py`](../ch42-agent-controls/agent_controls.py), [`ch42-agent-controls/budget_guard.py`](../ch42-agent-controls/budget_guard.py) |
| 43.1 | 43 | sample size for a monitored rate. To know a rate p within ± h at 95 percent confidence | [`ch43-evaluation/evaluation_economics.py`](../ch43-evaluation/evaluation_economics.py) |
| 43.2 | 43 | an imperfect judge. A judge has a sensitivity Se (it passes good answers) and a specificity Sp (it fails bad ones). Both are measured against human labels on a  | [`ch43-evaluation/evaluation_economics.py`](../ch43-evaluation/evaluation_economics.py), [`ch43-evaluation/judge.py`](../ch43-evaluation/judge.py) |
| 43.3 | 43 | two arms. To detect a drop of d between a canary and control (one-sided α = 0.05, power 0.8) | [`ch43-evaluation/evaluation_economics.py`](../ch43-evaluation/evaluation_economics.py) |
| 44.1 | 44 | Proportional splits the pool by each feature's direct spend. Equal splits it evenly. Two-part splits 20 percent evenly, as a readiness charge, and 80 percent by | [`ch44-shared-allocation/allocation.py`](../ch44-shared-allocation/allocation.py), [`ch44-shared-allocation/sql/44-01-activity-allocation.sql`](../ch44-shared-allocation/sql/44-01-activity-allocation.sql) |
| 44.2 | 44 | NAT or interface endpoint | [`ch44-shared-allocation/allocation.py`](../ch44-shared-allocation/allocation.py) |
| 45.1 | 45 | the reference attribution | [`ch45-tenant-attribution/tenant_attribution.py`](../ch45-tenant-attribution/tenant_attribution.py) |
| 46.1 | 46 | the driver forecast | [`ch46-forecasting/cost_forecast.py`](../ch46-forecasting/cost_forecast.py), [`ch46-forecasting/forecasting.py`](../ch46-forecasting/forecasting.py) |
| 47.1 | 47 | loss per event = excess USD per hour × min(natural duration, detection latency + response time) | [`ch47-anomaly-detection/anomaly_economics.py`](../ch47-anomaly-detection/anomaly_economics.py) |
| 47.2 | 47 | expected annual loss = Σ over anomaly types  occurrences per year × loss per event | [`ch47-anomaly-detection/anomaly_economics.py`](../ch47-anomaly-detection/anomaly_economics.py) |
| 48.1 | 48 | the value of an automatic stop | [`ch48-budgets/spend_limits.py`](../ch48-budgets/spend_limits.py), [`ch48-budgets/sql/48-01-daily-budget-fit.sql`](../ch48-budgets/sql/48-01-daily-budget-fit.sql) |
| 49.1 | 49 | cadence: value = Σ over regressions r  freq_r × excess_r per day × (days unnoticed without the report − lag) | [`ch49-showback/showback.py`](../ch49-showback/showback.py) |
| 50.1 | 50 | sets the floor | [`ch50-chargeback/pricing.py`](../ch50-chargeback/pricing.py), [`ch50-chargeback/sql/50-01-tenant-margin.sql`](../ch50-chargeback/sql/50-01-tenant-margin.sql) |
| 50.2 | 50 | prices options the same way | [`ch50-chargeback/pricing.py`](../ch50-chargeback/pricing.py) |
| 51.1 | 51 | choosing the approver | [`ch51-governance/governance.py`](../ch51-governance/governance.py) |
| 52.1 | 52 | classifying a control | [`ch52-security-cost/security_costs.py`](../ch52-security-cost/security_costs.py) |
| 53.1 | 53 | value density with dependencies | [`ch53-playbook/playbook.py`](../ch53-playbook/playbook.py) |
| 55.1 | 55 | severity: projected loss = excess USD per hour × 24 | [`ch55-anomaly-runbook/runbook.py`](../ch55-anomaly-runbook/runbook.py) |

<!-- END FORMULA INDEX -->
