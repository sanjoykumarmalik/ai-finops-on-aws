#!/usr/bin/env python3
"""Cost of Amazon Bedrock Guardrails per CompanyASaaSProd placement, and when a check pays. Chapter 30.

Guardrails bill per policy per text unit. A text unit holds up to 1,000 characters; longer text is
several units. Each configured policy that evaluates the text bills its own units. Regex PII masks and
word filters are free. InvokeGuardrailChecks (standalone checks with scores, no guardrail resource)
has its own, lower per-unit prices.

  units(text)  = ceil(characters / 1,000)
  cost         = sum over policies of units x price(policy)                              (Formula 30.1)
  a check pays when   p_incident x L x d  >  cost per request                            (Formula 30.2)
     p_incident = share of requests carrying the threat, L = loss per incident that gets through,
     d = share of those incidents the check stops that existing controls would not
  break-even incident rate  p* = cost per request / (L x d)

Prices: batch4 snapshot, us-east-1, 2026-12-10 [MEASURED]. Text sizes, shares, losses: [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
from tiered_prices import BATCH4, Tiers  # noqa: E402

BR = "AmazonBedrock"
POLICY_UT = {"content": "USE1-Guardrail-ContentPolicyUnitsConsumed",
             "topic": "USE1-Guardrail-TopicPolicyUnitsConsumed",
             "pii_ml": "USE1-Guardrail-SensitiveInformationPolicyPaidUnitsConsumed",
             "pii_regex": "USE1-Guardrail-SensitiveInformationPolicyFreeUnitsConsumed",
             "word": "USE1-Guardrail-WordPolicyUnitsConsumed",
             "grounding": "USE1-Guardrail-ContextualGroundingPolicyUnitsConsumed",
             "check_content": "USE1-GuardrailChecks-ContentFilterCheckUnitsConsumed",
             "check_prompt_attack": "USE1-GuardrailChecks-PromptAttackCheckUnitsConsumed",
             "check_pii": "USE1-GuardrailChecks-SensitiveInformationCheckUnitsConsumed"}
INVOICES = 1_200_000
INVOICE_CHARS = 14_400           # 3,610 tokens of OCR text at about 4 characters per token [ILLUSTRATIVE]
FREE_TEXT_SHARE = 0.30           # characters outside numeric table cells (notes, terms, descriptions)
ASSISTANT = {"questions": 180_000, "question_chars": 300, "answer_chars": 1_200, "source_chars": 10_000}


def units(chars):
    return max(1, math.ceil(chars / 1000))


def unit_prices(t):
    return {k: t.unit(BR, v) for k, v in POLICY_UT.items()}


def request_cost(p, policies, chars, blocks=1):
    """Formula 30.1 for `blocks` equal pieces of text totalling `chars` characters."""
    u = blocks * units(chars / blocks)
    return sum(u * p[k] for k in policies)


def extraction_options(p):
    full = request_cost(p, ["content", "topic", "pii_ml"], INVOICE_CHARS)
    pa_all = request_cost(p, ["check_prompt_attack"], INVOICE_CHARS)
    free = INVOICE_CHARS * FREE_TEXT_SHARE
    pa_free = request_cost(p, ["check_prompt_attack"], free)
    return {"A full guardrail on every invoice (content, topics, ML PII)": full,
            "B prompt-attack check on all invoice text": pa_all,
            "C prompt-attack check on free text only": pa_free,
            "D regex PII mask on model output (free)": request_cost(p, ["pii_regex"], 1600)}


def assistant_options(p):
    a = ASSISTANT
    q_in = request_cost(p, ["content", "topic"], a["question_chars"])
    out = request_cost(p, ["content"], a["answer_chars"])
    grounding = request_cost(p, ["grounding"], a["source_chars"] + a["question_chars"] + a["answer_chars"])
    return {"input: content + denied topics": q_in, "output: content": out,
            "output: contextual grounding (source + query + answer)": grounding}


def breakeven_rate(cost_per_request, loss, d):
    """Formula 30.2."""
    return cost_per_request / (loss * d)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    p = unit_prices(Tiers(BATCH4))
    ex, asst = extraction_options(p), assistant_options(p)
    if a.json:
        print(json.dumps({"extraction": ex, "assistant": asst}, indent=2))
        return ex
    print("Guardrails, us-east-1, 2026-12-10 [MEASURED prices]; text sizes [ILLUSTRATIVE].\n")
    print(f"Extraction ({INVOICES:,} invoices/month, {INVOICE_CHARS:,} characters each):")
    for k, v in ex.items():
        print(f"  {k:<62}${v:.5f}/invoice  ${v * INVOICES:>8,.0f}/month")
    print(f"\nPolicy assistant ({ASSISTANT['questions']:,} questions/month):")
    for k, v in asst.items():
        print(f"  {k:<62}${v:.5f}/question ${v * ASSISTANT['questions']:>8,.0f}/month")
    print("\nBreak-even incident rate (Formula 30.2), loss $5,000, incremental detection 0.6:")
    for k in list(ex)[:3]:
        r = breakeven_rate(ex[k], 5000, 0.6)
        print(f"  {k[:1]}: one incident in {1 / r:,.0f} invoices")
    return ex


if __name__ == "__main__":
    main()
