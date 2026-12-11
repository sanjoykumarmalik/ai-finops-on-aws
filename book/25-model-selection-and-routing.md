# Chapter 25. Model Selection and Routing

> **Field decision.** Which requests go to which model, and how do we prove the router saves money?

## 25.1 Route on the cost of failure, not on the price of a token

Most routing advice says to send easy requests to a cheap model and hard ones to an expensive model. The advice is correct, but it is usually priced wrong. It compares token prices. The number that matters is cost per successful outcome. At CompanyASaaSProd, an invoice that fails validation costs USD 3.00 of human review, and an invoice that passes validation but is wrong costs USD 30.00 of rework ([Chapter 3](03-ai-unit-economics.md)). A Claude Haiku 4.5 extraction attempt costs under one cent. So a route that adds one escape per thousand invoices costs three cents an invoice, which is more than the whole model bill.

This chapter prices six routing policies for CompanyASaaSProd's extraction path. Down-routing to a cheaper model loses money. Up-routing to a stronger model saves it. Then it shows how to measure a router in production, so the decision rests on CompanyASaaSProd's numbers rather than these illustrative ones.

## 25.2 The building blocks

**A segment rule.** A cheap, deterministic signal you know before the call. CompanyASaaSProd's rule ([`route_invoice.py`](../ch25-model-routing/route_invoice.py)): an invoice is *known* when its supplier template has at least 20 successful extractions for that tenant, its text layer passed [Chapter 17](17-data-quality-as-a-cost-lever.md)'s check, and it has at most three pages. Everything else is *novel*. In the illustrative traffic, 62 percent of invoices are known.

A segment rule is worth more than a learned difficulty classifier when it is cheap, explainable, and stable. You can audit "supplier seen 20 times" in a tenant dispute. You cannot audit a classifier score.

**A cascade.** Try one model, check the result, and escalate if the check fails. A cascade needs a check that is cheap and trustworthy. CompanyASaaSProd has one: the deterministic validator from [Chapter 3](03-ai-unit-economics.md) (totals add up, required fields present, supplier exists in the tenant's ERP). Without such a check, a cascade escalates on the model's own confidence, and that is much weaker evidence.

**Escalation is not free.** The retry carries the original prompt plus the validator's errors (400 tokens), and it adds the stronger model's latency to the slowest invoices. CompanyB's 30-minute service level absorbs a second call. An interactive feature might not.

**Bedrock Intelligent Prompt Routing.** A managed router that predicts, per request, whether the stronger of two models in the same family would answer better by more than a threshold you set (`responseQualityDifference`). It costs USD 1.00 per 1,000 requests in us-east-1 (Price List usage type `USE1-Prompt-Routing-requests`) [MEASURED]. Three limits from the user guide decide whether it applies:

- Both models must be from the same family. The supported list is Amazon Nova Lite and Nova Pro and some Meta Llama models. It does not include Claude models.
- It is optimized for English prompts.
- It "can't adjust routing decisions or responses based on application-specific performance data." It cannot see your validator, your review queue or your escapes.

So it cannot route CompanyASaaSProd's extraction. It could route the policy assistant, which is discussed in [Section 25.5](#255-when-a-managed-router-pays).

## 25.3 Worked example: six policies for invoice extraction

[`routing_cpso.py`](../ch25-model-routing/routing_cpso.py) evaluates each policy per segment with [Chapter 3](03-ai-unit-economics.md)'s formulas, then weights by segment share. One change is that the attempt cost now includes each model's tokenizer and thinking tokens:

**Formula 25.0:** attempt(m) = input × f_m × p_in + (output × f_m + thinking_m) × p_out

Here f_m is the model's token count relative to Claude Haiku 4.5. AWS states that Claude Haiku 5.5's new tokenizer produces about 30 percent more tokens for the same text, so f = 1.3. Adaptive thinking is on by default for Haiku 5.5, so thinking tokens are billed as output. [Chapter 26](26-prompt-and-output-token-budgets.md) measures both.

Per-attempt costs at the [Chapter 17](17-data-quality-as-a-cost-lever.md) prompt (4,610 input and 800 output tokens), us-east-1, Standard tier, 2026-12-10 [MEASURED prices; token factors and thinking tokens ILLUSTRATIVE]:

| Model | Input / output per 1M tokens | Cost per attempt |
|---|---|---|
| Amazon Nova Lite | USD 0.06 / 0.24 | USD 0.00047 |
| Claude Haiku 5.5 (f = 1.3, 400 thinking) | USD 0.11 / 0.55 | USD 0.00145 |
| Claude Haiku 4.5 | USD 1.10 / 5.50 | USD 0.00947 |
| Claude Sonnet 5.5 (f = 1.3, 600 thinking) | USD 2.20 / 11.00 | USD 0.03122 |

Quality by segment is in [`routing_assumptions.yaml`](../ch25-model-routing/routing_assumptions.yaml). The starting point is CompanyASaaSProd after Chapter 17. The review queue fell from 27,000 to about 11,700 invoices a month, so Claude Haiku 4.5 now has a blended first-pass rate of 0.9805 and an escape rate of 0.00245. The segment numbers blend back to those values. Every quality number is [ILLUSTRATIVE].

```bash
python3 ch25-model-routing/routing_cpso.py
```

```
policy                                   model $/mo  review  escape    CPSO  vs A $/mo
A all Haiku 4.5 (baseline)                   11,598  0.0098  0.0024  0.1175         +0
B known -> Nova Lite                          4,854  0.0139  0.0028  0.1372    +23,481
C escalate failures -> Sonnet 5.5            12,124  0.0056  0.0024  0.1053    -14,577
D C + novel -> Sonnet 5.5                    21,822  0.0049  0.0017  0.0903    -32,501
E all Sonnet 5.5                             37,935  0.0048  0.0015  0.0961    -25,586
F all Haiku 5.5 (parity, unmeasured)          1,777  0.0098  0.0024  0.1093     -9,821
```

This CPSO counts the extraction path only: model, review, rework, OCR and platform share. It does not include the cost of [Chapter 17](17-data-quality-as-a-cost-lever.md)'s cleaning steps or the invoices they hold back, so it is lower than [Chapter 17](17-data-quality-as-a-cost-lever.md)'s USD 0.1369. Compare policies with each other, not with Chapter 17.

What the table says:

- **Down-routing loses (B).** Nova Lite saves USD 6,744 a month in tokens, then adds about 5,000 reviews and 510 escapes a month. That is USD 23,481 a month worse. On known invoices alone, Nova Lite's 0.07-point escape gap costs USD 0.021 an invoice. That is more than twice the USD 0.009 it saves in tokens.
- **Escalating failures wins cheaply (C).** Only 2 percent of invoices fail Haiku 4.5's first attempt. Retrying them on Sonnet 5.5 instead of Haiku 4.5 adds USD 526 a month in tokens. In this example, it fixes 70 to 75 percent of them instead of 50 percent, which removes about 4,950 reviews a month.
- **Up-routing the hard segment wins most (D).** Sonnet 5.5 on novel invoices costs USD 0.022 more per invoice. It saves USD 0.030 in review and USD 0.055 in rework. Policy D nearly doubles the model bill and cuts CPSO by 23 percent. Sending everything to Sonnet 5.5 (E) is worse than D: on known invoices, Haiku 4.5 is already good enough, and Sonnet's premium buys little.
- **The new small model is the open question (F).** If Claude Haiku 5.5 matched Haiku 4.5's quality, switching would save USD 9,821 a month. Nobody has measured that.

## 25.4 How much worse can a cheaper model be?

**Formula 25.1:** a model that saves Δc per invoice in model cost stays ahead only while

  Δ(review rate) × C_review + Δ(escape rate) × C_rework < Δc

For Claude Haiku 5.5 against Haiku 4.5, Δc = USD 0.00802 per attempt. The tolerances are:

- Escapes may rise by at most 0.00027, which is 0.027 percentage points, with reviews unchanged.
- Reviews may rise by at most 0.00267, which is 0.27 percentage points, with escapes unchanged.

[Chapter 22](22-cost-of-experimentation-and-evaluation.md) showed what it costs to measure an escape-rate difference of that size offline: more than USD 140,000 of gold labels. That is why the decision goes to a production canary ([Chapter 23](23-measuring-training-roi.md)). Send 5 percent of known-segment traffic to Haiku 5.5. Track review rate daily and escapes as they surface over 30 days. Stop the canary if the review-rate difference crosses 0.27 points. The canary's exposure is bounded: at 5 percent of known traffic, a full 0.1-point escape regression for one month costs about USD 1,100.

Formula 25.1 also works in the other direction. For Sonnet 5.5 on novel invoices, Δc is negative: it costs USD 0.022 more. Sonnet must remove at least 0.074 points of escapes, or 0.74 points of reviews, to pay for itself. In the illustrative numbers it removes 0.18 and 1.0 points. Prove it with the same canary.

## 25.5 When a managed router pays

**Formula 25.2:** a router that charges F per request and moves a share s of requests from a model costing c_hi to one costing c_lo pays for itself only when

  s > F ÷ (c_hi − c_lo)

For CompanyASaaSProd's policy assistant (3,000 input and 300 output tokens per question), a Nova Lite call costs USD 0.000252 and a Nova Pro call USD 0.003360. The router fee of USD 0.001 is four times the cost of a Nova Lite call.

- If the assistant runs on **Nova Lite** today, a router can only move traffic *up* to Nova Pro. It adds cost on every request and can only improve quality.
- If it runs on **Nova Pro** today, the router must move more than 32 percent of questions to Nova Lite to cover its fee. To be worth deploying, it must move much more than that without losing answer quality.

Run Formula 25.2 before you deploy any router, managed or your own. A router you build yourself has no per-request fee, but it has engineering and evaluation costs ([Chapter 22](22-cost-of-experimentation-and-evaluation.md)). Spread those over its requests and apply the same test.

## 25.6 Measure the router with CPSO, by route

A router is a production change, and every claim in [Section 25.3](#253-worked-example-six-policies-for-invoice-extraction) has to be confirmed on the bill. Three pieces make that possible:

1. **Tag every call with its route.** [`route_invoice.py`](../ch25-model-routing/route_invoice.py) sets `requestMetadata` to `segment`, `route` and `attempt` on each `Converse` call. Invocation logs carry it ([Chapter 10](10-attributing-bedrock-usage.md)), and [Chapter 12](12-joining-telemetry-to-the-bill.md)'s ledger joins it to cost.
2. **Price each route with its outcomes.** Query 25.1 ([`sql/25-01-cpso-by-route.sql`](../ch25-model-routing/sql/25-01-cpso-by-route.sql)) groups the cost ledger by the models that served each trace (for example `claude-haiku-4-5>claude-sonnet-5-5` for an escalation). It joins outcomes and prices human review in, so a route that saves tokens but sends invoices to people looks as expensive as it is.
3. **Compare routes at equal mix.** If the router changes which invoices reach which model, comparing route CPSOs compares different invoices. Use the canary design: the same segment, randomly split between the old and new route. Compare the two halves.

```
route                                  traces  review_rate  model_cost_per_trace  cpso_model_plus_review
claude-haiku-4-5                        7,388       0.0000              0.009471                  0.0095
claude-sonnet-5-5                       4,560       0.0101              0.032030                  0.0624
claude-haiku-4-5>claude-sonnet-5-5         52       0.2500              0.042170                  0.7922
```

That is [SIMULATED OUTPUT] at 1 percent of CompanyASaaSProd's volume. Read the escalated row correctly. Its CPSO is high because escalated invoices are the hard ones. What matters is whether escalation makes the hard ones cheaper than they were before, which the canary comparison answers.

## 25.7 Lab 25.1: Price the policies and route one invoice

**Status:** [`routing_cpso.py`](../ch25-model-routing/routing_cpso.py), [`route_invoice.py`](../ch25-model-routing/route_invoice.py) and Query 25.1 are [TESTED-OFFLINE]: 5 tests, with botocore Stubber for `Converse` and DuckDB for the SQL. The live `Converse` calls and the Claude Sonnet 5.5 inference profile ID are [UNTESTED]. Check the profile ID with `aws bedrock list-inference-profiles --region us-east-1` before running the live step.

### Prerequisites

- Python 3.11 with [`requirements.txt`](../requirements.txt) installed.
- For the live step: model access to Claude Haiku 4.5 and Claude Sonnet 5.5 in us-east-1, and one invoice's OCR text in a file.

### Least-privilege permissions

[`iam-policy-lab-25-1.json`](../ch25-model-routing/iam-policy-lab-25-1.json) allows `bedrock:InvokeModel` (which also authorizes `Converse`) on the two US inference profiles. It allows the foundation models behind them only when the call arrives through a `us.` profile (`bedrock:InferenceProfileArn`). Confirm the profile's destination Regions with `aws bedrock get-inference-profile` and list every one. A missing Region fails some requests, not all of them.

### Execution

```bash
cd ch25-model-routing
python3 -m pytest -q
python3 routing_cpso.py
python3 routing_cpso.py --json > /tmp/policies.json
# live, one invoice, novel segment (goes straight to Sonnet 5.5):
python3 route_invoice.py --text sample-invoice.txt --tenant t-companyd --supplier s-123 --seen 0 --pages 1
```

To test your own quality numbers, edit [`routing_assumptions.yaml`](../ch25-model-routing/routing_assumptions.yaml) (copy it first) and rerun. The test `test_segments_blend_to_post_ch17_averages` will fail if your segment numbers no longer blend to your measured averages. Update it with them.

### Expected output [SIMULATED OUTPUT]

```
{
  "segment": "novel",
  "route": "novel:claude-sonnet-5-5>claude-sonnet-5-5",
  "status": "validated",
  "attempts": [{"model": "claude-sonnet-5-5", "usage": {"inputTokens": 5987, "outputTokens": 1612, ...}, "errors": []}]
}
```

### Cost exposure

One novel-segment invoice costs about USD 0.03 on Sonnet 5.5, or about USD 0.06 if it escalates. Offline steps cost nothing.

### Cleanup

None. Invocation logs from the live call stay in your [Chapter 10](10-attributing-bedrock-usage.md) log group under its retention policy.

## 25.8 Verification checklist

- [ ] Each routing policy is compared by CPSO, including review and rework, not by token price.
- [ ] The segment rule uses signals known before the call, and it can be explained to a tenant.
- [ ] Escalation is triggered by a deterministic check, not by the model's own confidence.
- [ ] Formula 25.1 tolerances are written down for any cheaper model, and a canary with stop rules tests them.
- [ ] Any router, managed or built, passes Formula 25.2 at the expected traffic mix.
- [ ] Every call carries `route` and `segment` in `requestMetadata`, and Query 25.1 runs weekly.
