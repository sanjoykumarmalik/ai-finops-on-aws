#!/usr/bin/env python3
"""CompanyASaaSProd's guardrail placements. Chapter 30.

Extraction (option C): pick the free-text regions of an invoice (lines outside tables and long table
cells), join them into one text, and score them with InvokeGuardrailChecks for prompt injection and
jailbreak only. The API returns scores, not actions: CompanyASaaSProd holds an invoice for review when any
score reaches HOLD_AT. Numbers and short cells are not sent: an instruction needs words.

Assistant: ApplyGuardrail on the answer with the retrieved policy text as grounding source and the
question as query (contextual grounding), using the guardrail in guardrail-assistant.yaml.

Text units are counted on the text you send, so send only what the check needs and check
usage.textUnits for your request shapes. Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] live.
"""
import re

HOLD_AT = 0.5                   # severity score at which an invoice goes to human review [ILLUSTRATIVE]
MIN_CELL_CHARS = 40
WORDS = re.compile(r"[A-Za-z]{3,}")


def free_text(lines, table_cells):
    """lines: text lines outside tables; table_cells: cell strings. Returns one text block."""
    keep = [l for l in lines if WORDS.search(l)]
    keep += [c for c in table_cells if len(c) >= MIN_CELL_CHARS and WORDS.search(c)]
    return "\n".join(keep)


def check_prompt_attack(br, text):
    if not text:
        return {"hold": False, "scores": {}, "text_units": 0}
    r = br.invoke_guardrail_checks(
        messages=[{"role": "user", "content": [{"text": text}]}],
        checks={"promptAttack": {"categories": [{"category": "PROMPT_INJECTION"}, {"category": "JAILBREAK"}]}})
    scores = {e["category"]: e["severityScore"] for e in r["results"].get("promptAttack", {}).get("results", [])}
    return {"hold": any(s >= HOLD_AT for s in scores.values()), "scores": scores,
            "text_units": r["usage"]["promptAttack"]["textUnits"]}


def check_grounding(br, guardrail_id, version, source, question, answer):
    r = br.apply_guardrail(
        guardrailIdentifier=guardrail_id, guardrailVersion=version, source="OUTPUT",
        content=[{"text": {"text": source, "qualifiers": ["grounding_source"]}},
                 {"text": {"text": question, "qualifiers": ["query"]}},
                 {"text": {"text": answer, "qualifiers": ["guard_content"]}}])
    return {"action": r["action"], "usage": r["usage"]}
