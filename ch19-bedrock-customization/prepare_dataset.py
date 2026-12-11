#!/usr/bin/env python3
"""Turn reviewer-corrected CompanyASaaSProd extractions into a Bedrock fine-tuning dataset.
Chapter 19, Lab 19.1.

Input: JSONL of {"invoice_id", "tenant_id", "ocr_text", "corrected_json", "reviewed_at"}.
Output: train.jsonl and validation.jsonl in the bedrock-conversation-2024 format
(system prompt, one user turn, one assistant turn), plus a cost estimate.

Rules applied, in order:
  1. Drop records whose corrected_json does not parse (they would teach broken JSON).
  2. Drop exact-duplicate ocr_text (Chapter 17 hashes), keeping the latest review.
  3. Cap each tenant at --tenant-cap share so one large tenant does not dominate.
  4. Hold out --validation share, split by invoice_id hash so reruns are stable.
  5. Enforce the 20,000-sample and 32k-context limits before anything is uploaded.
Token counts are estimated at 4 characters per token; confirm with CountTokens on a sample.
Status: [TESTED-OFFLINE].
"""
import argparse
import hashlib
import json
import pathlib
import sys
from collections import defaultdict

import bedrock_customization_cost as bcc
from tiered_prices import Tiers

SYSTEM = ("Extract the invoice into the CompanyASaaSProd JSON schema v3. Return only JSON. "
          "Use null for fields that are not on the document.")


def _h(s):
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)


def build(records, tenant_cap=0.4, validation=0.1, chars_per_token=4.0, max_samples=bcc.MAX_SAMPLES):
    dropped = defaultdict(int)
    latest = {}
    for r in records:
        try:
            json.loads(r["corrected_json"])
        except (ValueError, TypeError):
            dropped["bad_json"] += 1
            continue
        key = hashlib.sha256(r["ocr_text"].encode()).hexdigest()
        if key in latest:
            dropped["duplicate"] += 1
            if r["reviewed_at"] <= latest[key]["reviewed_at"]:
                continue
        latest[key] = r
    rows = sorted(latest.values(), key=lambda r: _h(r["invoice_id"]))
    cap = max(1, int(tenant_cap * len(rows)))
    per_tenant, kept = defaultdict(int), []
    for r in rows:
        if per_tenant[r["tenant_id"]] >= cap:
            dropped["tenant_cap"] += 1
            continue
        per_tenant[r["tenant_id"]] += 1
        kept.append(r)
    train, val, tokens = [], [], 0
    for r in kept:
        rec = {"schemaVersion": "bedrock-conversation-2024", "system": [{"text": SYSTEM}],
               "messages": [{"role": "user", "content": [{"text": r["ocr_text"]}]},
                            {"role": "assistant", "content": [{"text": json.dumps(json.loads(r["corrected_json"]),
                                                                                  separators=(",", ":"))}]}]}
        n = (len(SYSTEM) + len(r["ocr_text"]) + len(rec["messages"][1]["content"][0]["text"])) / chars_per_token
        if n > bcc.MAX_CONTEXT:
            dropped["too_long"] += 1
            continue
        (val if _h(r["invoice_id"]) % 1000 < validation * 1000 else train).append(rec)
        tokens += n if _h(r["invoice_id"]) % 1000 >= validation * 1000 else 0
    if len(train) > max_samples:
        dropped["over_limit"] += len(train) - max_samples
        train = train[:max_samples]
    return train, val, {"train": len(train), "validation": len(val), "train_tokens": round(tokens),
                        "dropped": dict(dropped), "per_tenant": dict(per_tenant)}


def write(path, rows):
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("corrections")
    ap.add_argument("--out", default=".")
    ap.add_argument("--model", default="nova-lite", choices=list(bcc.MODELS))
    ap.add_argument("--epochs", type=int, default=2)
    a = ap.parse_args(argv)
    recs = [json.loads(line) for line in open(a.corrections) if line.strip()]
    train, val, stats = build(recs)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    write(out / "train.jsonl", train)
    write(out / "validation.jsonl", val)
    avg = stats["train_tokens"] / max(1, stats["train"])
    cost = bcc.training_cost(Tiers(), a.model, stats["train"], avg, a.epochs)
    print(json.dumps({**stats, "avg_tokens": round(avg), "est_training_usd": round(cost, 2)}))


if __name__ == "__main__":
    sys.exit(main())
