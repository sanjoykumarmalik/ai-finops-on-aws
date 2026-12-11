# Chapter 37. Self-Hosting versus Bedrock: The Break-Even

> **Field decision.** At what volume does self-hosting this model beat Bedrock on CPSO?

## 37.1 The proposal

After Chapters 33 to 35, CompanyASaaSProd's ML platform team knows how to run GPUs efficiently, and it has a proposal. The policy assistant could answer with gpt-oss-20b, OpenAI's open-weight model, instead of the managed model it uses today. "We already run GPU nodes. Self-hosting an open model will be cheaper than paying per token."

The proposal mixes two decisions, and this chapter separates them:

1. **Which model?** gpt-oss-20b or another. That is a quality decision, made with [Chapter 22](22-cost-of-experimentation-and-evaluation.md)'s evaluation and [Chapter 25](25-model-selection-and-routing.md)'s routing method.
2. **Who hosts it?** Amazon Bedrock, which serves gpt-oss-20b on demand, or CompanyASaaSProd, on EKS with vLLM. That is a cost decision, and it is this chapter's subject.

Comparing the *same weights* both ways isolates the hosting decision. Quality is held equal by construction, though you should still check that the managed and self-hosted versions behave the same on your evaluation set, since serving stacks differ.

## 37.2 What each side costs

**Bedrock** charges per token [MEASURED: Price List AmazonBedrock offer 20261204184017, us-east-1, 2026-12-10]:

| gpt-oss-20b | Input, USD per million tokens | Output, USD per million tokens |
|---|---|---|
| On-demand (Standard) | 0.07 | 0.30 |
| Flex | 0.035 | 0.15 |
| Priority | 0.1225 | 0.525 |
| Batch | 0.035 | 0.15 |

The OpenAI-compatible usage types (`openai.gpt-oss-20b-mantle-*`) carry the same prices. The Price List has no cache-read rows for gpt-oss-20b, and the Bedrock model page does not list prompt caching for it.

The assistant's answer step uses about 3,000 input and 300 output tokens per question ([Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md)). On Bedrock that is USD 0.30 per 1,000 questions, or USD 0.15 on Flex.

**Self-hosting** has three parts:

- **Instances.** gpt-oss-20b on one NVIDIA L40S (g6e.xlarge, 48 GB, USD 1.861 an hour on-demand; USD 0.96474 on a 3-year no-upfront Compute Savings Plan). At least two instances, in two Availability Zones, for an interactive service ([Chapter 35](35-autoscaling-and-scale-to-zero.md)).
- **Throughput.** 12,000 prefill tokens and 1,800 decode tokens a second per GPU at the SLO (time to first token ≤ 1 second, ≥ 30 tokens a second per stream) [ILLUSTRATIVE; replace with your load test]. That is 2.40 questions a second per GPU, used up to 70 percent.
- **Fixed costs** [ILLUSTRATIVE]: a quarter of a platform engineer (USD 4,000 a month loaded), observability and logs (USD 150), an evaluation run for each model or server upgrade (USD 300), and image and model storage (USD 50). Total: USD 4,500 a month.

Bedrock's price also includes things this list leaves out on purpose, because they are hard to price: on-call, security patching of the serving stack, capacity risk, and the time to adopt a new model version. Every one of them makes self-hosting worse, so leaving them out favors the proposal.

## 37.3 Formula 37.1: the break-even volume

Self-hosting has a fixed cost F (the instance floor plus people) and a marginal cost m per request once the fleet scales above its floor. Bedrock has no fixed cost and a price b per request. The break-even volume is:

```
V* = F / (b − m)        if m < b
no break-even           if m ≥ b
```

The second line is the one people forget. If one more request costs more on your GPUs than on Bedrock, no volume makes self-hosting cheaper. Scale makes the fixed cost smaller per request, but it cannot fix a marginal cost that is too high.

For gpt-oss-20b on g6e.xlarge, on-demand:

```
m = USD 1.861 / (2.40 × 0.70 × 3,600) = USD 0.308 per 1,000 questions
b = USD 0.300 per 1,000 questions
```

m is above b. Self-hosting loses on every question, before the platform engineer is paid.

## 37.4 Worked example: when the break-even exists

[`breakeven.py`](../ch37-self-host-breakeven/breakeven.py) evaluates the hourly fleet against the [Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md) traffic shape. Each hour gets max(2, ⌈load / usable capacity⌉) instances. It then searches for V*.

```bash
python3 ch37-self-host-breakeven/breakeven.py
```

```
gpt-oss-20b, 3,000 in / 300 out per request; us-east-1 2026-12-10. Throughput and labor [ILLUSTRATIVE].
  Bedrock on-demand $0.300 per 1K requests (Flex $0.150); self-host marginal $0.308 per 1K on g6e.xlarge at 70% of 2.40 req/s
  Today (180,000 requests/month): Bedrock $54, self-host $7,217

  Break-even monthly volume (Formula 37.1):
    hardware only, on-demand                      no break-even
    hardware only, floor on 3y Compute SP         no break-even
    fully loaded, on-demand                       no break-even
    fully loaded, floor on 3y Compute SP          no break-even
    fully loaded vs Bedrock Flex tier             no break-even
    fully loaded, 2/3 of input prefix-cached      45.4M requests (252x today)
    fully loaded, cached + all hours on 3y SP     25.2M requests (140x today)
    fully loaded, cached + 3y SP + 1.5x tuning    22.3M requests (124x today)
```

Today the comparison is not close. The assistant answers 180,000 questions a month. Bedrock charges USD 54 for them. Self-hosting costs USD 7,217, of which USD 2,717 is the two-instance floor and USD 4,500 is the fixed cost.

The first five rows have no break-even at any volume. Committing the floor to a Savings Plan lowers the fixed cost but not the marginal one. Bedrock's Flex tier halves b, which moves it further from m.

The last three rows show what would have to be true for self-hosting to win:

- **A large cacheable prefix.** The assistant's prompt carries a fixed system prompt and policy context. If two-thirds of every prompt is a shared prefix, vLLM's automatic prefix caching skips most of the prefill. Capacity rises to 4.0 questions a second and m falls to USD 0.185 per 1,000. Bedrock does not document prompt caching for this model, so this is a real advantage of self-hosting. The break-even exists, at 45.4 million questions a month, 252 times today's volume.
- **Commitments on all hours.** If every instance-hour is on a 3-year Compute Savings Plan, the break-even falls to 25.2 million. This is an upper bound, since Formula 36.1 would never commit the diurnal peak.
- **Serving optimizations** worth 1.5 times the throughput (speculative decoding, better batching, quantization that passes evaluation) bring it to 22.3 million.

Even the most favorable row needs 124 times today's volume. At that volume, the assistant would be CompanyASaaSProd's largest workload.

## 37.5 The decision

CompanyASaaSProd keeps gpt-oss-20b, if [Chapter 22](22-cost-of-experimentation-and-evaluation.md)'s evaluation selects it, on Amazon Bedrock. Self-hosting is not cheaper at any plausible volume for this model and request profile.

The answer to the field decision is a rule with three triggers. CompanyASaaSProd reopens the question for any model when one of these becomes true:

1. **Volume.** Query 37.1 shows a model's monthly request-equivalents above half of its computed V*.
2. **Marginal cost.** A load test shows m below b, for example after a change in serving technology or a new instance generation. Without that, no volume justifies the project.
3. **Availability.** The model CompanyASaaSProd needs is not available on Bedrock, or a fine-tuned variant cannot be served there at a comparable price ([Chapter 19](19-bedrock-model-customization-costs.md) covers Bedrock's custom model deployment).

When self-hosting does win, it usually wins for one of two structural reasons: a prefix cache that the managed service does not offer, or sustained, flat, high utilization that commitments can cover. Neither describes an interactive assistant with 180,000 questions a month.

The broader lesson of Part VI is in the 7,217 against 54. Running GPUs well (Chapters 33 to 36) is worth a lot when you must run them. It is not, on its own, a reason to run more of them.

## 37.6 Watch the volume

Query 37.1 sums Bedrock tokens for open-weight models whose self-hosting you have modeled. It converts them into request-equivalents of the modeled profile and divides by the break-even from [`breakeven.py`](../ch37-self-host-breakeven/breakeven.py).

```sql
-- excerpt; full query in ch37-self-host-breakeven/sql/37-01-bedrock-volume-vs-breakeven.sql
SELECT model_family,
       ROUND(cost_usd, 2) AS cost_usd,
       ROUND(GREATEST(input_tokens / ${in_tok}, output_tokens / ${out_tok}), 0) AS request_equivalents,
       ROUND(GREATEST(input_tokens / ${in_tok}, output_tokens / ${out_tok}) / ${breakeven_requests}, 4)
         AS share_of_breakeven
FROM tokens ORDER BY cost_usd DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

Usage is converted to tokens with `pricing_unit` (1K or 1M tokens), as in Query 12.1. The larger of the two ratios is used, so a profile with more input or output than modeled counts as more requests, not fewer. Alert when `share_of_breakeven` exceeds 0.5. For a model with no break-even, set `${breakeven_requests}` very large and watch only `cost_usd`.

## 37.7 Lab 37.1: Measure the request profile, then rerun the break-even

### Prerequisites

- Access to `openai.gpt-oss-20b-1:0` in Amazon Bedrock, us-east-1.
- Python 3.11+ and boto3.
- A JSON file of 50 to 200 representative assistant prompts sampled from production, with personal data removed.

### Least-privilege permissions

[`ch37-self-host-breakeven/iam-policy-lab-37-1.json`](../ch37-self-host-breakeven/iam-policy-lab-37-1.json) allows `bedrock:InvokeModel` (which also authorizes `Converse`) only on the gpt-oss-20b foundation model in us-east-1, and Athena query actions on the `finops` workgroup.

### Execution

```bash
python3 ch37-self-host-breakeven/bedrock_probe.py prompts.json
# edit IN_TOK / OUT_TOK (and, after a load test, PREFILL_TPS / DECODE_TPS) in breakeven.py, then:
python3 ch37-self-host-breakeven/breakeven.py
```

[`bedrock_probe.py`](../ch37-self-host-breakeven/bedrock_probe.py) sends each prompt with `Converse`, tags it with `requestMetadata` for the invocation logs ([Chapter 8](08-account-structure.md)), and reports the mean input and output tokens and the cost per 1,000 requests.

If the `batch5` price snapshot is rebuilt with [`ch31-sagemaker-inference/snapshot_batch5.py`](../ch31-sagemaker-inference/snapshot_batch5.py), run `ch37-self-host-breakeven/snapshot_bedrock_oss.py <AmazonBedrock index.csv>` afterward to add the gpt-oss rows back.

Status: [`bedrock_probe.py`](../ch37-self-host-breakeven/bedrock_probe.py) and [`snapshot_bedrock_oss.py`](../ch37-self-host-breakeven/snapshot_bedrock_oss.py) [TESTED-OFFLINE] with botocore Stubber and a synthetic CSV; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
{
  "requests": 100,
  "mean_input": 2984.3,
  "mean_output": 291.7,
  "usd_per_1k_requests": 0.2964
}
```

### Cost exposure

100 requests of this profile cost about USD 0.03 on Bedrock. A self-hosted load test, if you run one, costs USD 1.861 per g6e.xlarge hour.

### Cleanup

Nothing to delete. Terminate any load-test instances.

## 37.8 Verification checklist

- [ ] The hosting comparison uses the same model weights on both sides, and an evaluation confirmed equal quality.
- [ ] The marginal self-hosted cost per request (m) was computed from a load test at the SLO, not from peak benchmark throughput.
- [ ] The fixed cost includes people, evaluation of upgrades and observability, and the instance floor that availability requires.
- [ ] The comparison was made against the cheapest Bedrock tier the workload's latency allows (Standard, Flex or Batch).
- [ ] Query 37.1 runs monthly for every modeled open-weight model, with an alert at half of V*.
