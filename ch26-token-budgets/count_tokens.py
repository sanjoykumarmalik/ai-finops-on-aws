#!/usr/bin/env python3
"""Count the input tokens of the same prompt on several models with the CountTokens API, and
report each model's token factor relative to Claude Haiku 4.5. Chapter 26.

CountTokens is free ("Using the CountTokens API doesn't incur charges"). Some Claude models,
including those that launch with cross-Region inference only, do not support it on bedrock-runtime;
for those, the User Guide points to Anthropic's count_tokens API on the bedrock-mantle endpoint.
This script records such models as unsupported instead of guessing.

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] live.
Usage:  python3 count_tokens.py --prompt sample-prompt.txt --system system.txt
"""
import argparse
import json
import pathlib

import boto3
from botocore.exceptions import ClientError

MODELS = {"claude-haiku-4-5": "anthropic.claude-haiku-4-5-20251001-v1:0",
          "claude-haiku-5-5": "anthropic.claude-haiku-5-5",
          "nova-lite": "amazon.nova-lite-v1:0"}
REFERENCE = "claude-haiku-4-5"


def count(br, model_id, system, prompt):
    body = {"messages": [{"role": "user", "content": [{"text": prompt}]}], "system": [{"text": system}]}
    return br.count_tokens(modelId=model_id, input={"converse": body})["inputTokens"]


def factors(br, system, prompt, models=MODELS):
    out = {}
    for key, mid in models.items():
        try:
            out[key] = {"input_tokens": count(br, mid, system, prompt)}
        except ClientError as e:
            out[key] = {"input_tokens": None, "error": e.response["Error"]["Code"]}
    ref = out.get(REFERENCE, {}).get("input_tokens")
    for v in out.values():
        v["factor_vs_haiku_4_5"] = round(v["input_tokens"] / ref, 3) if ref and v["input_tokens"] else None
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--system", required=True)
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args(argv)
    br = boto3.client("bedrock-runtime", region_name=a.region)
    print(json.dumps(factors(br, pathlib.Path(a.system).read_text(), pathlib.Path(a.prompt).read_text()), indent=2))


if __name__ == "__main__":
    main()
