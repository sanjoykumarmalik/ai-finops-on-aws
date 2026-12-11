#!/usr/bin/env python3
"""CompanyASaaSProd's extraction router (policy D in Chapter 25).

1. Segment: an invoice is "known" when its supplier template has at least MIN_TEMPLATE_SEEN
   successful extractions for this tenant, its text layer passed Chapter 17's check and it has at
   most 3 pages. Everything else is "novel". The rule is deterministic and costs nothing to run.
2. First attempt: known -> Claude Haiku 4.5, novel -> Claude Sonnet 5.5.
3. Validate with the deterministic validator (Chapter 3). On failure, retry ONCE on Claude Sonnet 5.5
   with the validator's errors appended. Anything still failing goes to human review.

Every call carries requestMetadata (route, segment, attempt, trace_id) so Chapter 12's ledger and
Query 25.1 can price each route. Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] live.

Usage (one invoice, live, costs about USD 0.02):
  python3 route_invoice.py --text invoice.txt --tenant t-companyd --supplier s-123 --seen 0 --pages 1
"""
import argparse
import json
import pathlib

import boto3
import yaml

HERE = pathlib.Path(__file__).resolve().parent
CFG = yaml.safe_load((HERE / "routing_assumptions.yaml").read_text())
MIN_TEMPLATE_SEEN = 20
ROUTES = {"known": ("claude-haiku-4-5", "claude-sonnet-5-5"),
          "novel": ("claude-sonnet-5-5", "claude-sonnet-5-5")}
MAX_TOKENS = 1200          # Chapter 26 sets this from the measured output distribution
SYSTEM = "Extract the invoice into the CompanyASaaSProd JSON schema. Return only JSON."


def segment(seen_count, text_layer_ok, pages):
    return "known" if seen_count >= MIN_TEMPLATE_SEEN and text_layer_ok and pages <= 3 else "novel"


def model_id(key):
    return CFG["models"][key]["model_id"]


def _call(br, key, text, meta):
    r = br.converse(modelId=model_id(key), system=[{"text": SYSTEM}],
                    messages=[{"role": "user", "content": [{"text": text}]}],
                    inferenceConfig={"maxTokens": MAX_TOKENS, "temperature": 0},
                    requestMetadata=meta)
    out = "".join(c.get("text", "") for c in r["output"]["message"]["content"])
    return out, r["usage"]


def default_validator(output):
    """Stand-in for the Chapter 3 validator: valid JSON with the required header fields."""
    try:
        doc = json.loads(output)
    except ValueError as e:
        return [f"not JSON: {e}"]
    return [f"missing {k}" for k in ("supplier", "invoice_number", "total") if k not in doc]


def extract(br, text, *, tenant, trace_id, seen_count, text_layer_ok=True, pages=1, validator=default_validator):
    seg = segment(seen_count, text_layer_ok, pages)
    first, retry = ROUTES[seg]
    route = f"{seg}:{first}>{retry}"
    meta = {"app": "companyasaasprod", "feature": "extraction", "tenant_id": tenant, "trace_id": trace_id,
            "segment": seg, "route": route}
    attempts = []
    out, usage = _call(br, first, text, {**meta, "attempt": "1"})
    errors = validator(out)
    attempts.append({"model": first, "usage": usage, "errors": errors})
    if errors:
        fix = f"{text}\n\nYour previous answer failed validation: {'; '.join(errors)}. Return corrected JSON."
        out, usage = _call(br, retry, fix, {**meta, "attempt": "2"})
        errors = validator(out)
        attempts.append({"model": retry, "usage": usage, "errors": errors})
    status = "validated" if not errors else "human_review"
    return {"segment": seg, "route": route, "status": status, "attempts": attempts, "output": out}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True)
    ap.add_argument("--tenant", required=True)
    ap.add_argument("--supplier", required=True)
    ap.add_argument("--seen", type=int, default=0)
    ap.add_argument("--pages", type=int, default=1)
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args(argv)
    br = boto3.client("bedrock-runtime", region_name=a.region)
    r = extract(br, pathlib.Path(a.text).read_text(), tenant=a.tenant, trace_id=f"lab25-{a.supplier}",
                seen_count=a.seen, pages=a.pages)
    print(json.dumps({k: v for k, v in r.items() if k != "output"}, indent=2, default=str))


if __name__ == "__main__":
    main()
