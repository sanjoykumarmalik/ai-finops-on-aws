#!/usr/bin/env python3
"""Token budgets per CompanyASaaSProd transaction type, and what each budget lever is worth. Chapter 26.

Billing counts the tokens a request actually uses. maxTokens changes no bill: it bounds the tail
and it changes how much on-demand quota each request holds while it runs. Bedrock deducts
input + maxTokens from the TPM quota when a request starts, and settles to
input + cache writes + output x burndown when it ends (User Guide, "How tokens are counted").

  Formula 26.1  monthly value of a lever = attempts x (d_in x p_in + d_out x p_out)
  Formula 26.2  requests per minute a TPM quota Q admits
                  at the start of each request:   Q / (input + maxTokens)
                  once settled:                    Q / (input + output x burndown)
  Formula 26.3  maxTokens = smallest K with P(output > K) <= target truncation rate, x headroom

Prices: batch4 snapshot, us-east-1, 2026-12-10 [MEASURED]. Prompt composition, lever sizes and the
output-length sample: [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
from tiered_prices import BATCH4, Tiers  # noqa: E402

FM = "AmazonBedrockFoundationModels"
HAIKU45 = ("Claude Haiku 4.5", "USE1-MP:USE1_InputTokenCount-Units", "USE1-MP:USE1_OutputTokenCount-Units")
ATTEMPTS = 1_200_000 * 1.0195            # post-Chapter 17 first-pass 0.9805, one retry
BURNDOWN = {"claude-haiku-4-5": 5}       # "all other Anthropic models version 4.7 and below": 5x

# The Chapter 17 extraction prompt (4,610 input tokens) and its 800-token output, by part.
EXTRACTION = {"input": {"instructions": 380, "few_shot_examples": 0, "json_schema_in_prompt": 620,
                        "document_text": 3610},
              "output": {"json_pretty": 800}}

LEVERS = [
    # name, d_input, d_output, evidence needed before adoption
    ("compact JSON output (no indentation, omit null fields)", 0, -240,
     "none: same fields, parsed identically; check with the validator"),
    ("schema enforced by outputConfig.textFormat; prompt keeps field descriptions only", -380, 0,
     "Chapter 22 paired evaluation: first-pass rate must not drop"),
    ("drop line-item description echo (ERP keeps the PDF)", 0, -110,
     "product decision: tenants must agree the field is not needed"),
]


def price(t):
    return t.unit(FM, HAIKU45[1], HAIKU45[0]), t.unit(FM, HAIKU45[2], HAIKU45[0])


def lever_values(t, attempts=ATTEMPTS):
    p_in, p_out = price(t)
    return [{"lever": n, "d_in": di, "d_out": do, "usd_month": -attempts * (di * p_in + do * p_out), "evidence": ev}
            for n, di, do, ev in LEVERS]


def rpm_under_quota(quota_tpm, tokens_in, max_tokens, tokens_out, burndown):
    """Formula 26.2."""
    return {"at_start": quota_tpm / (tokens_in + max_tokens), "settled": quota_tpm / (tokens_in + tokens_out * burndown)}


def output_sample(n=20_000, seed=26, median=800, sigma=0.22, tail_share=0.0006):
    """Simulated output lengths: log-normal body plus a tail of long line-item invoices."""
    r = random.Random(seed)
    xs = [r.lognormvariate(math.log(median), sigma) for _ in range(n)]
    for i in r.sample(range(n), int(n * tail_share)):
        xs[i] = r.uniform(1800, 3200)
    return [round(x) for x in xs]


def choose_max_tokens(sample, target=0.001, headroom=1.10, step=50):
    """Formula 26.3: the smallest K (rounded up to `step`) with P(out > K) <= target, times headroom."""
    s = sorted(sample)
    k = s[min(len(s) - 1, math.ceil((1 - target) * len(s)) - 1)]
    k = math.ceil(k * headroom / step) * step
    return {"max_tokens": k, "truncation_rate": sum(1 for x in sample if x > k) / len(sample)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quota-tpm", type=float, default=2_000_000)
    a = ap.parse_args(argv)
    t = Tiers(BATCH4)
    levers = lever_values(t)
    sample = output_sample()
    k = choose_max_tokens(sample)
    tin = sum(EXTRACTION["input"].values())
    compact = choose_max_tokens([round(x * 0.7) for x in sample])
    configs = {"maxTokens 4096, pretty JSON (800 out)": (4096, 800),
               f"maxTokens {k['max_tokens']}, pretty JSON (800 out)": (k["max_tokens"], 800),
               f"maxTokens {compact['max_tokens']}, compact JSON (560 out)": (compact["max_tokens"], 560)}
    q = {name: rpm_under_quota(a.quota_tpm, tin, mt, out, BURNDOWN["claude-haiku-4-5"])
         for name, (mt, out) in configs.items()}
    res = {"levers": levers, "max_tokens": k, "quota": q}
    if a.json:
        print(json.dumps(res, indent=2))
        return res
    p_in, p_out = price(t)
    print(f"Claude Haiku 4.5, us-east-1, 2026-12-10: ${p_in * 1e6:.2f} in / ${p_out * 1e6:.2f} out per 1M tokens; "
          f"{ATTEMPTS:,.0f} attempts/month\n")
    for lv in levers:
        print(f"  {lv['usd_month']:>8,.0f} $/mo  {lv['lever']}\n               evidence: {lv['evidence']}")
    print(f"\nmaxTokens for <= 0.1% truncation: {k['max_tokens']} (simulated truncation {k['truncation_rate']:.3%})")
    print(f"Requests per minute under a {a.quota_tpm:,.0f} TPM quota (Formula 26.2, burndown 5x); the lower bound binds:")
    for name, v in q.items():
        print(f"  {name:<40}{v['at_start']:>6,.0f} at start{v['settled']:>6,.0f} settled")
    return res


if __name__ == "__main__":
    main()
