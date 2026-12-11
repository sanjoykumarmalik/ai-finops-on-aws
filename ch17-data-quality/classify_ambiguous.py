#!/usr/bin/env python3
"""Second-stage document classifier for submissions the keyword score cannot decide
(dq_steps.route_document == "classify"). Chapter 17, Lab 17.2.

Sends the first 6,000 characters (about 1,500 tokens) to Amazon Nova Micro through the
us. cross-Region inference profile and asks for one word. requestMetadata carries the
Chapter 10 attribution keys so the cost lands on feature "dq-classifier", not "extraction".

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against the live service.
Cost exposure for the lab: 20 calls x ~1,550 tokens on Nova Micro, well under USD 0.01.
"""
import argparse
import json
import sys

import boto3

MODEL_ID = "us.amazon.nova-micro-v1:0"
LABELS = ("invoice", "credit_note", "statement", "remittance", "other")
SYSTEM = ("You label accounts-payable documents. Answer with exactly one word from: "
          + ", ".join(LABELS) + ". An invoice requests payment for goods or services.")


def classify(brt, text, tenant_id, plan, trace_id, max_chars=6000):
    resp = brt.converse(
        modelId=MODEL_ID,
        system=[{"text": SYSTEM}],
        messages=[{"role": "user", "content": [{"text": text[:max_chars]}]}],
        inferenceConfig={"maxTokens": 5, "temperature": 0},
        requestMetadata={"app": "companyasaasprod", "tenant_id": tenant_id, "plan": plan,
                         "feature": "dq-classifier", "trace_id": trace_id},
    )
    word = resp["output"]["message"]["content"][0]["text"].strip().lower().rstrip(".")
    label = word if word in LABELS else "other"
    u = resp.get("usage", {})
    return {"label": label, "raw": word, "input_tokens": u.get("inputTokens", 0),
            "output_tokens": u.get("outputTokens", 0)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", help="UTF-8 text files (OCR output)")
    ap.add_argument("--tenant-id", default="t-companyd")
    ap.add_argument("--plan", default="starter")
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args(argv)
    brt = boto3.client("bedrock-runtime", region_name=a.region)
    for i, f in enumerate(a.files):
        r = classify(brt, open(f, encoding="utf-8").read(), a.tenant_id, a.plan, f"lab17-{i:04d}")
        print(json.dumps({"file": f, **r}))


if __name__ == "__main__":
    sys.exit(main())
