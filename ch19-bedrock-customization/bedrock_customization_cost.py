#!/usr/bin/env python3
"""Cost of customizing an Amazon Nova model on Amazon Bedrock, from dataset to retirement.
Chapter 19.

  training   = records x avg tokens per record x epochs x price per 1K tokens / 1000   (Formula 19.1)
  storage    = USD 1.95 per custom model per month, from creation until deletion
  inference  = custom-model usage types, billed at the base model's on-demand token rate
  lifecycle  = training per retrain x retrains + storage x models kept x months + evaluation
Nova 2 Lite reinforcement fine-tuning (RFT) is billed per training hour, not per token.

Prices [MEASURED]: common/pricing/batch3-us-east-1-2026-12-10.json (AmazonBedrock offer).
Dataset sizes, hours and token profiles [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "common"))
from tiered_prices import Tiers  # noqa: E402

MODELS = {  # key: (model name in snapshot, usage-type stem)
    "nova-micro": ("Nova Micro", "NovaMicro"),
    "nova-lite": ("Nova Lite", "NovaLite"),
    "nova-pro": ("Nova Pro", "NovaPro"),
    "nova-2-lite": ("Nova 2.0 Lite", "Nova2.0Lite"),
}
MAX_SAMPLES, MAX_CONTEXT = 20_000, 32_000      # Nova understanding-model SFT limits on Bedrock


def training_cost(t, key, records, tokens_per_record, epochs):
    if records > MAX_SAMPLES:
        raise ValueError(f"{records} records exceeds the {MAX_SAMPLES} sample limit")
    if tokens_per_record > MAX_CONTEXT:
        raise ValueError(f"{tokens_per_record} tokens per record exceeds the {MAX_CONTEXT} context limit")
    name, stem = MODELS[key]
    return records * tokens_per_record * epochs * t.unit("AmazonBedrock", f"USE1-{stem}-Customization-Training", name)


def per_call(t, key, tokens_in, tokens_out):
    name, stem = MODELS[key]
    return (tokens_in * t.unit("AmazonBedrock", f"USE1-{stem}-input-tokens-custom-model", name)
            + tokens_out * t.unit("AmazonBedrock", f"USE1-{stem}-output-tokens-custom-model", name))


def lifecycle(t, key, records=20_000, tokens_per_record=7_000, epochs=2, months=24, retrain_every=6,
              models_kept=2, eval_usd_per_run=900.0, calls_per_month=1_200_000, tokens_in=1_800, tokens_out=700):
    name, stem = MODELS[key]
    train = training_cost(t, key, records, tokens_per_record, epochs)
    runs = 1 + (months - 1) // retrain_every
    storage = t.unit("AmazonBedrock", f"USE1-{stem}-Customization-Storage", name) * models_kept * months
    inference = per_call(t, key, tokens_in, tokens_out) * calls_per_month * months
    return {"model": key, "training_per_run": train, "runs": runs, "training_total": train * runs,
            "storage_total": storage, "evaluation_total": eval_usd_per_run * runs,
            "inference_total": inference, "inference_per_call": per_call(t, key, tokens_in, tokens_out),
            "customization_share": (train * runs + storage + eval_usd_per_run * runs)
            / (train * runs + storage + eval_usd_per_run * runs + inference)}


def rft_cost(t, hours):
    return hours * t.unit("AmazonBedrock", "USE1-Nova2.0Lite-RFT-Training-Hours", "Nova 2.0 Lite")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=int, default=20_000)
    ap.add_argument("--tokens-per-record", type=int, default=7_000)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t = Tiers()
    rows = [lifecycle(t, k, a.records, a.tokens_per_record, a.epochs) for k in MODELS]
    if a.json:
        print(json.dumps(rows, indent=2))
        return rows
    print(f"AmazonBedrock offer {t.version('AmazonBedrock')}, us-east-1. "
          f"{a.records:,} records x {a.tokens_per_record:,} tokens x {a.epochs} epochs; 24 months, retrain every 6.")
    print(f"{'model':<13}{'train $/run':>12}{'runs':>6}{'storage $':>11}{'eval $':>9}{'$/call':>11}{'inference $':>13}{'custom %':>10}")
    for r in rows:
        print(f"{r['model']:<13}{r['training_per_run']:>12,.0f}{r['runs']:>6}{r['storage_total']:>11,.2f}"
              f"{r['evaluation_total']:>9,.0f}{r['inference_per_call']:>11.6f}{r['inference_total']:>13,.0f}"
              f"{r['customization_share']*100:>9.1f}%")
    for h in (10, 40):
        print(f"Nova 2 Lite RFT, {h} training hours: ${rft_cost(t, h):,.0f} per run")
    return rows


if __name__ == "__main__":
    main()
