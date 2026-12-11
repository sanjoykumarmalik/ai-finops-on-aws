#!/usr/bin/env python3
"""Lab 37.1: measure your real request profile on Bedrock before you model self-hosting.
Sends N representative prompts to gpt-oss-20b with Converse and reports mean input and output tokens and
cost per 1,000 requests at the snapshot prices. Feed the token means into breakeven.py (IN_TOK, OUT_TOK).
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import argparse
import json
import pathlib
import sys

import boto3

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
from tiered_prices import BATCH5, Tiers  # noqa: E402

MODEL_ID = "openai.gpt-oss-20b-1:0"


def probe(brt, prompts, max_tokens=400):
    tin = tout = 0
    for p in prompts:
        r = brt.converse(modelId=MODEL_ID, messages=[{"role": "user", "content": [{"text": p}]}],
                         inferenceConfig={"maxTokens": max_tokens},
                         requestMetadata={"app": "companyasaasprod", "feature": "assistant", "lab": "37-1"})
        tin += r["usage"]["inputTokens"]
        tout += r["usage"]["outputTokens"]
    n = len(prompts)
    t = Tiers(BATCH5)
    per_1k = 1000 * (tin / n * t.unit("AmazonBedrock", "USE1-gpt-oss-20b-input-tokens")
                     + tout / n * t.unit("AmazonBedrock", "USE1-gpt-oss-20b-output-tokens"))
    return {"requests": n, "mean_input": tin / n, "mean_output": tout / n, "usd_per_1k_requests": per_1k}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("prompts", help="JSON file: a list of prompt strings (sampled from production, PII removed)")
    a = ap.parse_args()
    prompts = json.loads(pathlib.Path(a.prompts).read_text())
    print(json.dumps(probe(boto3.client("bedrock-runtime", region_name="us-east-1"), prompts), indent=2))
