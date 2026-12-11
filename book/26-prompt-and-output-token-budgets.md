# Chapter 26. Prompt and Output Token Budgets

> **Field decision.** What is the token budget per transaction type?

## 26.1 A budget is a contract, not a cap

A token budget states how many input, output and thinking tokens one transaction of a given type is allowed to use. It works like a latency SLO. You write it down and measure it in production. When a request breaks it, the cause is something you can name: a tenant whose prompts drift, a prompt change that added examples, a model upgrade with a different tokenizer, a document type that produces long outputs.

This chapter sets CompanyASaaSProd's extraction budget, prices the levers that move it, and separates the two jobs `maxTokens` does. It does not cut the bill, because Bedrock bills the tokens a request actually uses. It bounds the tail, and it decides how much of your on-demand quota each request holds while it runs.

## 26.2 Where the 4,610 tokens go

After [Chapter 17](17-data-quality-as-a-cost-lever.md)'s cleaning, one extraction request carries 4,610 input tokens and returns 800 output tokens. Split by part [ILLUSTRATIVE, measured the same way with [`count_tokens.py`](../ch26-token-budgets/count_tokens.py)]:

| Part | Tokens | Who controls it |
|---|---|---|
| Instructions | 380 | Prompt owner |
| JSON schema text in the prompt | 620 | Prompt owner |
| Document text (OCR output after [Chapter 17](17-data-quality-as-a-cost-lever.md)) | 3,610 | Data pipeline |
| Output: pretty-printed JSON, nulls included | 800 | Prompt owner and output format |

The document text is the largest part, and [Chapter 17](17-data-quality-as-a-cost-lever.md) has already cut it. The rest is format, and format is cheap to change.

## 26.3 Worked example: three levers and their evidence

[`token_budget.py`](../ch26-token-budgets/token_budget.py) prices each lever with **Formula 26.1**:

  monthly value = attempts × (Δ input × p_in + Δ output × p_out)

The inputs are Claude Haiku 4.5 at USD 1.10 and USD 5.50 per million input and output tokens (us-east-1, 2026-12-10) and 1,223,400 attempts a month (1.2M invoices at a first-pass rate of 0.9805, with one retry).

```bash
python3 ch26-token-budgets/token_budget.py
```

```
     1,615 $/mo  compact JSON output (no indentation, omit null fields)
               evidence: none: same fields, parsed identically; check with the validator
       511 $/mo  schema enforced by outputConfig.textFormat; prompt keeps field descriptions only
               evidence: Chapter 22 paired evaluation: first-pass rate must not drop
       740 $/mo  drop line-item description echo (ERP keeps the PDF)
               evidence: product decision: tenants must agree the field is not needed
```

Prices are [MEASURED]. Lever sizes are [ILLUSTRATIVE].

Each lever needs a different kind of evidence, and that is the point of listing it:

- **Compact output** changes formatting only. Output tokens cost five times as much as input tokens, so removing 240 output tokens is worth more than removing 1,000 input tokens. Adopt it after the validator passes on a day of traffic.
- **Moving the schema into `outputConfig.textFormat`** changes what the model sees. Structured output guarantees the shape. It does not guarantee the values. Run a [Chapter 22](22-cost-of-experimentation-and-evaluation.md) paired evaluation before you adopt it. The User Guide does not say whether the schema in `outputConfig` is billed as input tokens. Compare `usage.inputTokens` before and after, and use the measured difference instead of the 380 assumed here.
- **Dropping a field** is a product change. The token saving is real, but it is not engineering's to take.

Together the three are worth about USD 2,900 a month, about 2 percent of CompanyASaaSProd's extraction CPSO. That is useful, but it is smaller than any routing decision in Chapter 25. A budget matters less for what it saves today than for catching drift before it compounds.

## 26.4 Structured output: what it buys and what it costs

[`extraction_request.py`](../ch26-token-budgets/extraction_request.py) sends the invoice schema ([`invoice_schema.json`](../ch26-token-budgets/invoice_schema.json)) as `outputConfig.textFormat` with `type: json_schema`. Three facts from the User Guide shape how you use it:

- **It removes a failure class.** Output that does not parse can no longer reach the validator. Some of CompanyASaaSProd's first-attempt failures were malformed JSON, and each one cost a retry. Measure how many before you credit the saving.
- **Its limits are strict.** Every object must set `additionalProperties` to `false`. There is no `minimum`, `maximum`, `minLength`, `maxLength`, `multipleOf`, recursive schema or external `$ref`. A schema may have at most 12 optional properties and 16 union-typed properties. Breaking a rule returns a `400 ValidationException` at run time, so `lint_schema()` checks the rules before deployment.
- **A new schema has a cold start.** Bedrock compiles the grammar on first use, which can take about 90 seconds, and caches it for 24 hours. Set the client read timeout to at least 120 seconds. Do not generate per-tenant schema variants: each variant pays its own compile and holds its own cache entry.

If a response reaches `maxTokens` first, structured output returns incomplete JSON with `stopReason` set to `max_tokens`. `extract()` retries once at twice the cap and counts the event. A rising truncation count means the budget is out of date.

## 26.5 maxTokens: the tail and the quota

**Formula 26.3** sets `maxTokens`: take the smallest K such that the measured share of outputs longer than K is at or below the truncation rate you accept. Multiply by a headroom factor and round up. For the simulated output distribution in [`token_budget.py`](../ch26-token-budgets/token_budget.py), which has a log-normal body around 800 tokens and a thin tail of long line-item invoices, a 0.1 percent target and 10 percent headroom give 1,800 tokens.

The cap does not change the bill. It changes throughput. The User Guide describes the accounting: when a request starts, Bedrock deducts input tokens plus `maxTokens` from the tokens-per-minute (TPM) quota and throttles the request if the quota is exhausted. When the request ends, it settles the charge to input tokens, plus cache writes, plus output tokens times a *burndown rate*, and returns the rest. Claude Haiku 4.5's burndown rate is 5. The guide lists that rate for "all other Anthropic models version 4.7 and below". Check the table for the model you use, because newer Claude models have different rates.

**Formula 26.2** follows. Under a quota of Q TPM, the requests per minute you can start are at most Q ÷ (input + maxTokens). The requests per minute you can sustain are at most Q ÷ (input + output × burndown). The lower of the two binds.

```
Requests per minute under a 2,000,000 TPM quota (Formula 26.2, burndown 5x); the lower bound binds:
  maxTokens 4096, pretty JSON (800 out)      230 at start   232 settled
  maxTokens 1800, pretty JSON (800 out)      312 at start   232 settled
  maxTokens 1300, compact JSON (560 out)     338 at start   270 settled
```

The 2,000,000 TPM quota is [ILLUSTRATIVE]. Check your own in Service Quotas.

Reading it:

- **For a 5x model, output tokens set the throughput.** 800 output tokens consume 4,000 quota tokens. Cutting `maxTokens` from 4,096 to 1,800 lifts the start bound, but the settled bound stays at 232 requests a minute.
- **Compact output pays twice.** It saves USD 1,615 a month on the bill. It also raises sustained throughput by 16 percent within the same quota. That is worth more to CompanyB's 30-minute service level than the dollars.
- **For 1:1 models such as Nova Lite, `maxTokens` matters more.** A cap far above the real output size can reserve several times what the request will use, and you get throttled at a fraction of the quota. The User Guide's advice is to "try reducing max_tokens to better approximate the size of your completions".

## 26.6 Thinking tokens and effort

Models with adaptive or extended thinking bill thinking as output tokens. For Claude models, those tokens count against `maxTokens`. `outputConfig.effort` accepts `low`, `medium`, `high`, `xhigh` and `max`. Claude Haiku 5.5 thinks by default at `medium`.

What thinking costs depends on the output price. At Haiku 5.5's USD 0.55 per million, 400 thinking tokens cost USD 0.00022 an attempt, about USD 270 a month at CompanyASaaSProd's volume. At Sonnet 5.5's USD 11.00, 600 thinking tokens cost USD 0.0066 an attempt, which is a fifth of the attempt. On [Chapter 25](25-model-selection-and-routing.md)'s policy D, about 473,000 Sonnet attempts a month, that is about USD 3,100 a month. Lowering effort is a quality change like any other: test it with the [Chapter 25](25-model-selection-and-routing.md) canary. Set the budget for thinking separately from the budget for the answer, so drift in either one is visible.

## 26.7 Tokenizers: count, do not convert

A budget written in Claude Haiku 4.5 tokens is wrong for another model. AWS states that Claude Haiku 5.5's tokenizer produces about 30 percent more tokens for the same text. [Chapter 25](25-model-selection-and-routing.md)'s prices include that factor. Measure it on your own prompts instead of trusting a rule of thumb. [`count_tokens.py`](../ch26-token-budgets/count_tokens.py) sends the same system prompt and document to each model through the `CountTokens` API, which is free. It reports each model's factor relative to Haiku 4.5.

Some Claude models, including those that launch with cross-Region inference only, do not support `CountTokens` on `bedrock-runtime`. The User Guide points to Anthropic's `count_tokens` API on the `bedrock-mantle` endpoint for those. The script records them as unsupported instead of guessing.

## 26.8 Measure compliance

Query 26.1 ([`sql/26-01-token-budget-compliance.sql`](../ch26-token-budgets/sql/26-01-token-budget-compliance.sql)) reads [Chapter 12](12-joining-telemetry-to-the-bill.md)'s invocation-log view and reports, per feature:

- the share of requests over the input and output budgets;
- the share of token spend that sits above budget.

The budgets live in a `VALUES` list at the top of the query, so a budget change is a reviewed code change.

```
   feature  requests  input_budget  avg_input  share_over_input  output_budget  avg_output  share_over_output  over_budget_cost_share
 assistant      1864          3500     3208.0            0.3439            400       352.0             0.3321                  0.0388
extraction     12516          4800     6016.0            1.0000            900       800.0             0.1825                  0.1242
```

That is [SIMULATED OUTPUT] at 1 percent of volume. The simulated logs still carry [Chapter 3](03-ai-unit-economics.md)'s 6,000-token prompt, so every extraction request is over the post-[Chapter 17](17-data-quality-as-a-cost-lever.md) budget. This is exactly what the query should report if the cleaning steps were switched off.

## 26.9 Lab 26.1: Count, budget and check compliance

**Status:** [`token_budget.py`](../ch26-token-budgets/token_budget.py), [`extraction_request.py`](../ch26-token-budgets/extraction_request.py), [`count_tokens.py`](../ch26-token-budgets/count_tokens.py) and Query 26.1 are [TESTED-OFFLINE]: 6 tests, with botocore Stubber for `Converse` and `CountTokens` and DuckDB for the SQL. The live calls are [UNTESTED].

### Prerequisites

- Python 3.11 with [`requirements.txt`](../requirements.txt) installed.
- For the live step: model access to the models in `count_tokens.MODELS`, and a sample prompt and system prompt saved as text files. Use a synthetic invoice, not a customer document.

### Least-privilege permissions

[`iam-policy-lab-26-1.json`](../ch26-token-budgets/iam-policy-lab-26-1.json) allows only `bedrock:CountTokens` on three foundation models. It allows no inference, so the lab cannot incur model charges. Query 26.1 uses [Chapter 12](12-joining-telemetry-to-the-bill.md)'s Athena permissions.

### Execution

```bash
cd ch26-token-budgets
python3 -m pytest -q
python3 token_budget.py --quota-tpm 2000000
python3 -c "import extraction_request as e; print(e.lint_schema(e.SCHEMA) or 'schema OK')"
python3 count_tokens.py --prompt sample-prompt.txt --system system.txt
```

### Expected output [SIMULATED OUTPUT]

```
{
  "claude-haiku-4-5": {"input_tokens": 4610, "factor_vs_haiku_4_5": 1.0},
  "claude-haiku-5-5": {"input_tokens": null, "error": "ValidationException", "factor_vs_haiku_4_5": null},
  "nova-lite": {"input_tokens": 4402, "factor_vs_haiku_4_5": 0.955}
}
```

A `ValidationException` means the model does not support `CountTokens` on `bedrock-runtime`. Use the `bedrock-mantle` route in [Section 26.7](#267-tokenizers-count-do-not-convert) for that model.

### Cost exposure

None. `CountTokens` is not charged, and the rest of the lab runs offline. Query 26.1 scans the invocation-log table, which costs cents per run ([Chapter 12](12-joining-telemetry-to-the-bill.md)).

### Cleanup

None.

## 26.10 Verification checklist

- [ ] Each transaction type has written input, output and thinking budgets, and the prompt parts behind them.
- [ ] Each budget lever lists the evidence it needs: validator, paired evaluation or product decision.
- [ ] `maxTokens` is set from the measured output distribution (Formula 26.3), and `max_tokens` stop reasons are counted.
- [ ] Quota headroom is checked with the model's burndown rate (Formula 26.2), not just its token price.
- [ ] Structured-output schemas pass `lint_schema()`, and schemas change rarely.
- [ ] Token factors are measured with `CountTokens` for every model in the routing policy.
- [ ] Query 26.1 runs weekly, and the budgets in its `VALUES` list match the written budgets.
