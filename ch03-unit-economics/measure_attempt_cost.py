#!/usr/bin/env python3
"""Measure the real token profile and cost per attempt of a Bedrock model.

Chapter 3, Lab 3.2. Replaces the [ILLUSTRATIVE] token counts in
common/companyasaasprod_assumptions.yaml with [MEASURED] values from your account.

For each sample document in --samples (one .txt file per invoice, OCR text),
the script calls the Bedrock Converse API once per model, records the usage
block returned by the API (inputTokens, outputTokens, cacheRead/WriteInputTokens),
the server-side latency (metrics.latencyMs), and prices it from the snapshot.

Converse API reference:
  https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html
Request metadata (tags the call in invocation logs, Chapter 10):
  https://docs.aws.amazon.com/bedrock/latest/userguide/cost-mgmt-request-metadata.html

Status: [UNTESTED] against a live account. Request and response shapes were
checked against the botocore 1.44.22 service model for bedrock-runtime.

Usage:
  python3 measure_attempt_cost.py --samples ./samples --out measured.csv \
     --model claude-haiku-4-5=us.anthropic.claude-haiku-4-5-20251001-v1:0 \
     --model nova-micro=us.amazon.nova-micro-v1:0

  The left side of each --model must be a candidate key in
  common/companyasaasprod_assumptions.yaml (it selects the price rows). The right
  side is the model ID or inference profile ID you are entitled to call; list
  them with:  aws bedrock list-inference-profiles --region us-east-1
"""
import argparse
import csv
import pathlib
import statistics
import sys
import time

import boto3
import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "common"))
from pricing_lookup import PriceBook  # noqa: E402

SYSTEM = (
    "You extract supplier invoices. Return only JSON with keys: supplier_name, "
    "invoice_number, invoice_date (YYYY-MM-DD), currency, subtotal, tax, total, "
    "line_items[{description, quantity, unit_price, amount}]. Use null when absent."
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", action="append", required=True, metavar="KEY=MODEL_ID")
    ap.add_argument("--max-tokens", type=int, default=1500)
    ap.add_argument("--region", default="us-east-1")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(HERE.parent / "common/companyasaasprod_assumptions.yaml"))
    prices = PriceBook(cfg["meta"]["pricing_snapshot"])
    brt = boto3.client("bedrock-runtime", region_name=args.region)
    files = sorted(pathlib.Path(args.samples).glob("*.txt"))
    if not files:
        sys.exit("no *.txt samples found")

    rows = []
    for spec in args.model:
        key, model_id = spec.split("=", 1)
        cand = cfg["extraction"]["candidates"][key]
        p_in, p_out = prices.per_unit_ref(cand["price_input"]), prices.per_unit_ref(cand["price_output"])
        for f in files:
            t0 = time.perf_counter()
            resp = brt.converse(
                modelId=model_id,
                system=[{"text": SYSTEM}],
                messages=[{"role": "user", "content": [{"text": f.read_text()}]}],
                inferenceConfig={"maxTokens": args.max_tokens, "temperature": 0},
                requestMetadata={"app": "companyasaasprod", "lab": "ch03-measure", "candidate": key},
            )
            wall_ms = (time.perf_counter() - t0) * 1000
            u = resp["usage"]
            cost = u["inputTokens"] * p_in + u["outputTokens"] * p_out
            rows.append({
                "candidate": key, "model_id": model_id, "sample": f.name,
                "input_tokens": u["inputTokens"], "output_tokens": u["outputTokens"],
                "cache_read": u.get("cacheReadInputTokens", 0),
                "cache_write": u.get("cacheWriteInputTokens", 0),
                "server_latency_ms": resp["metrics"]["latencyMs"],
                "wall_ms": round(wall_ms), "stop_reason": resp["stopReason"],
                "cost_usd": round(cost, 8),
            })

    with open(args.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"Pricing: {prices.stamp}")
    for key in sorted({r["candidate"] for r in rows}):
        rs = [r for r in rows if r["candidate"] == key]
        lat = sorted(r["server_latency_ms"] for r in rs)
        p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
        print(f"{key:<18} n={len(rs):<4} in={statistics.mean(r['input_tokens'] for r in rs):>7.0f} "
              f"out={statistics.mean(r['output_tokens'] for r in rs):>6.0f} "
              f"$/attempt={statistics.mean(r['cost_usd'] for r in rs):.6f} p95_ms={p95} "
              f"truncated={sum(r['stop_reason'] == 'max_tokens' for r in rs)}")


if __name__ == "__main__":
    main()
