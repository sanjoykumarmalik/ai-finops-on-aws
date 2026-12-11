# Chapter 22. The Cost of Experimentation and Evaluation

> **Field decision.** How many examples does an evaluation need to answer its question, what does one run cost, and which questions are too expensive to answer offline?

## 22.1 Evaluation is a purchase of certainty

Chapters 17 through 21 each ended with a quality claim that the economics depend on. [Chapter 17](17-data-quality-as-a-cost-lever.md) assumed a first-pass fall of 0.6 points. [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) assumed a first-pass gain of 1.3 points. [Chapter 19](19-bedrock-model-customization-costs.md) assumed that Nova Lite would match Haiku. Every one of those numbers came from an evaluation. Each evaluation has a sample size, a cost, and a chance of giving the wrong answer.

Teams usually size evaluations by habit: "500 examples." This chapter sizes them by the question asked. The answer is often surprising. Some questions cost USD 130 to answer. Others cost more than the decision they inform is worth.

## 22.2 Sample size from the question

CompanyASaaSProd's main quality metric is the first-pass rate: the share of invoices that pass deterministic validation on the first attempt. The question "is B better than A?" becomes "is the difference d = p_B − p_A real?" The required sample size grows with 1/d². Halving the effect you need to detect quadruples the cost.

**Formula 22.1 (unpaired, two arms):** n per arm = (z₁₋α/₂ √(2p̄q̄) + z₁₋β √(p_A q_A + p_B q_B))² ÷ d²

**Formula 22.2 (paired, McNemar):** n = (z₁₋α/₂ √p_d + z₁₋β √(p_d − d²))² ÷ d², where p_d is the share of invoices on which the two models disagree (one passes, the other fails).

Use the paired design whenever you can. Run both models on the *same* invoices. Most invoices pass or fail under both models, and they carry no information about the difference. Only the disagreements count. That is why a paired evaluation needs 2.5 to 4.3 times fewer invoices in the table below.

**What you measure decides what you must label.** First pass is measured by CompanyASaaSProd's validators, so an evaluation needs only invoices, not labels. An *escape* is an invoice that passed validation and was still wrong, and only a gold label reveals one. At USD 3.00 per label ([Chapter 3](03-ai-unit-economics.md)'s reviewer cost), escape-rate questions are a different order of cost.

**Formula 22.3:** run cost = n × (candidate cost + baseline cost per invoice) + new gold labels × label cost + engineering hours × rate

Use Bedrock batch inference for the baseline. Claude Haiku 4.5 batch is priced at USD 0.55 and USD 2.75 per million input and output tokens, half the on-demand rate [MEASURED].

## 22.3 Worked example: CompanyASaaSProd's open questions

```bash
python3 ch22-experimentation/eval_budget.py
```

```
question                                     n unpaired/arm  n paired  tokens $    run $   cap $  runs  route
FT Nova Lite >= Haiku (FP* 0.954)                   681,749   156,976       787      907   3,018     3  offline
FT escape rate 0.003 vs 0.004 (gold labels)          54,749    47,091       236  141,629   3,018     0  production canary
R retrieval lifts first pass 0.955 -> 0.968           3,438     1,391        13      133  11,145    83  offline
F few-shot lifts first pass 0.955 -> 0.962           12,743     4,003        38      158   5,648    35  offline
```

The settings are α = 0.05 and power = 0.8. Effects and disagreement rates are [ILLUSTRATIVE]. Each run includes 1 engineering hour at USD 120.

**Large effects are cheap to confirm.** Retrieval's 1.3-point lift needs 1,391 paired invoices: USD 13 in tokens and USD 133 a run. Even if the effect is smaller than hoped, a few runs settle it.

**Thin margins are expensive.** [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) found that the fine-tuned model must reach a first pass of 0.954 to pay back, just 0.1 points below Haiku. Telling a 0.1-point gap from zero takes 156,976 paired invoices. That is about four days of CompanyASaaSProd's traffic, and USD 907 a run. [Chapter 19](19-bedrock-model-customization-costs.md)'s lifecycle uses that figure. The thin margin in the business case becomes a recurring evaluation cost, and evaluation becomes the largest customization cost for a small model.

**Some questions cannot be answered offline at a sensible price.** Telling an escape rate of 0.3 percent from 0.4 percent takes 47,091 gold-labelled invoices: USD 141,629. That is 94 percent of the fine-tuning case's entire NPV. CompanyASaaSProd does not buy that evaluation. It answers the question in production. A canary sends 5 percent of traffic to the candidate, and ERP corrections arrive over the following weeks as free labels ([Chapter 23](23-measuring-training-roi.md)).

## 22.4 How much evaluation a decision can afford

**Formula 22.4:** evaluation cap = share × decision NPV (CompanyASaaSProd uses 2 percent of the [Chapter 18](18-prompt-retrieve-fine-tune-or-train.md) 24-month NPV). If one adequately powered run costs more than the cap, the question goes to a production canary.

The cap does two jobs. It stops a team spending more on certainty than the decision is worth. It also stops the opposite failure: under-powered "500-example" evaluations that cannot detect the effect the business case depends on. An evaluation that cannot detect the effect is not cheap. It is waste with a reassuring number attached.

CompanyASaaSProd's rules:

1. Write the question as an effect size *before* sizing the evaluation. "Is FT good enough?" is not a question. "Is FT's first pass at least 0.954?" is one.
2. Use paired designs and the batch tier. Use validator-measured metrics when they answer the question.
3. Tag every experiment: an `experiment` resource tag on batch jobs, training jobs and custom models, and an `experiment` session tag on the roles that make on-demand evaluation calls ([Chapter 10](10-attributing-bedrock-usage.md)).
4. Give each experiment a budget equal to its Formula 22.4 cap ([`experiment-budget.yaml`](../ch22-experimentation/experiment-budget.yaml)), and review Query 22.1 weekly.

## 22.5 Lab 22.1: Budget an experiment and find untagged evaluation spend

**Status:** [`eval_budget.py`](../ch22-experimentation/eval_budget.py), Query 22.1 and [`experiment-budget.yaml`](../ch22-experimentation/experiment-budget.yaml) are [TESTED-OFFLINE]. There are 5 tests, and the template is cfn-lint clean. Deploying the stack and running Query 22.1 on Athena are [UNTESTED].

### Prerequisites

- The CUR 2.0 table from Chapter 7.
- `experiment` activated as a cost-allocation tag ([Chapter 9](09-tagging-strategy.md)). IAM principal tags also need CUR's `INCLUDE_IAM_PRINCIPAL_DATA` option.
- An email address for alerts.

### Least-privilege permissions

[`iam-policy-lab-22-1.json`](../ch22-experimentation/iam-policy-lab-22-1.json) grants:

- CloudFormation actions on stacks named `experiment-budget-*`.
- `budgets:ViewBudget` and `budgets:ModifyBudget` on budgets named `experiment-*`.
- Athena query actions in one workgroup, read access to the CUR, and write access to the results prefix.

### Execution

```bash
python3 -m pytest -q ch22-experimentation
python3 ch22-experimentation/eval_budget.py
aws cloudformation create-stack --stack-name experiment-budget-exp-22-ft-nova-lite-v3 \
  --template-body file://ch22-experimentation/experiment-budget.yaml \
  --parameters ParameterKey=ExperimentId,ParameterValue=exp-22-ft-nova-lite-v3 \
               ParameterKey=LimitUSD,ParameterValue=3018 ParameterKey=AlertEmail,ParameterValue=<you@example.com>
sed -e "s|\${cur_table}|cur2.companyasaasprod_cur|g" -e "s|\${period}|2026-11|g" \
  ch22-experimentation/sql/22-01-experiment-spend.sql > /tmp/q22.sql
aws athena start-query-execution --work-group finops --query-string file:///tmp/q22.sql
```

### Expected output [SIMULATED OUTPUT]

| experiment | service | cost | first_seen | last_seen |
|---|---|---|---|---|
| (untagged-eval) | AmazonBedrock | 41.20 | 2026-11-02 | 2026-11-29 |
| exp-22-fewshot | AmazonBedrock | 158.40 | 2026-11-12 | 2026-11-13 |
| exp-22-ft-nova-lite-v3 | AmazonBedrock | 1,467.15 | 2026-11-18 | 2026-11-21 |
| exp-22-ft-nova-lite-v3 | AmazonSageMaker | 0.00 | | |

An `(untagged-eval)` row means a role or job ran evaluation work without an experiment tag. Find it with [Chapter 10](10-attributing-bedrock-usage.md)'s principal breakdown, and fix the tag before the next run.

### Cost exposure

AWS Budgets: at most a few cents a day for one budget; check the AWS Budgets pricing page for your account's free allowance. One Athena query over one month of CUR: under USD 0.05.

### Cleanup

```bash
aws cloudformation delete-stack --stack-name experiment-budget-exp-22-ft-nova-lite-v3
```

## 22.6 Verification checklist

- [ ] Every experiment states its question as an effect size and its sample size comes from Formula 22.1 or 22.2.
- [ ] Paired designs and batch pricing are used where the models allow them.
- [ ] Questions that need gold labels are priced with the label cost. Those above the Formula 22.4 cap go to a production canary.
- [ ] Each experiment has an `experiment` tag on its resources and roles, and a budget at its cap.
- [ ] Query 22.1 shows no `(untagged-eval)` spend above a few dollars a month.
