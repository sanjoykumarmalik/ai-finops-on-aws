#!/usr/bin/env python3
"""Send the same cache-friendly request twice and report cache writes and reads. Chapter 27, Lab 27.1.

The first call should report cacheWriteInputTokens near the prefix size; the second, seconds later,
cacheReadInputTokens near it. A second call that writes again means the prefix changed, it is under
the model's minimum, or the request reached a server that does not hold the entry (cache hits are not
guaranteed). Uses synthetic tenant text only. Status: [TESTED-OFFLINE] with Stubber; [UNTESTED] live.
"""
import argparse
import json
import time

import boto3

import prompt_builder as pb

SHARED = "You extract supplier invoices for CompanyASaaSProd. " + "Field guide: " + "x " * 1200
TENANT = "[tenant:t-demo] Supplier aliases and GL hints for a synthetic tenant. " + "alias " * 3500


def probe(br, model_id, ttl="5m", pause=2.0):
    out = []
    for i in range(2):
        req = pb.build(model_id, SHARED, 1300, "t-demo", TENANT, 3600, ttl, f"INVOICE {i}",
                       meta={"feature": "lab27", "trace_id": f"lab27-{i}"})
        req["inferenceConfig"] = {"maxTokens": 50, "temperature": 0}
        u = br.converse(**req)["usage"]
        out.append({"call": i + 1, "input": u["inputTokens"], "cache_write": u.get("cacheWriteInputTokens", 0),
                    "cache_read": u.get("cacheReadInputTokens", 0)})
        if i == 0:
            time.sleep(pause)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="us.anthropic.claude-haiku-4-5-20251001-v1:0")
    ap.add_argument("--ttl", default="5m", choices=["5m", "1h"])
    a = ap.parse_args(argv)
    br = boto3.client("bedrock-runtime", region_name="us-east-1")
    print(json.dumps(probe(br, a.model, a.ttl), indent=2))


if __name__ == "__main__":
    main()
