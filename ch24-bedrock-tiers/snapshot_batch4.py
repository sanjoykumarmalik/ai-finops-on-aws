#!/usr/bin/env python3
"""Build common/pricing/batch4-us-east-1-2026-12-10.json from the AWS Price List bulk API.
Chapter 24 (used by Chapters 24 to 30).

Downloads the current us-east-1 CSV of each offer, keeps OnDemand rows whose usage type matches
one of the patterns below, and writes them in the snapshot format read by common/tiered_prices.py.
The Price List is public; no AWS credentials are needed.
Status: [TESTED-OFFLINE] (filtering tested on fixture rows); the download ran on 2026-12-10.
"""
import csv
import datetime as dt
import io
import json
import pathlib
import re
import sys
import urllib.request

BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{offer}/current/us-east-1/index.csv"
KEEP = {
    "AmazonBedrockFoundationModels": {
        "models": {"Claude Haiku 4.5", "Claude Haiku 5.5", "Claude Sonnet 4.5", "Claude Sonnet 5.5", "Claude Opus 5.5"},
        "pattern": r".*"},
    "AmazonBedrock": {
        "models": None,
        "pattern": r"^USE1-(Nova(Micro|Lite|Pro)|Nova2\.0(Lite|Pro))-(input|output|cache|ProvisionedThroughput)"
                   r"|^USE1-Guardrail|^USE1-GuardrailChecks|^USE1-Prompt-Routing"},
    "AmazonBedrockService": {"models": None, "pattern": r"haiku-4-5"},
}


def rows_from_csv(text, models, pattern):
    lines = text.splitlines()
    meta = {}
    for ln in lines[:5]:
        parts = next(csv.reader([ln]))
        if len(parts) == 2:
            meta[parts[0]] = parts[1]
    out = []
    for r in csv.DictReader(io.StringIO("\n".join(lines[5:]))):
        ut = r.get("usageType", "")
        if r.get("TermType") != "OnDemand" or not ut.startswith("USE1"):
            continue
        model = r.get("Model") or None
        if models is not None and model not in models:
            continue
        if not re.search(pattern, ut):
            continue
        out.append({"usagetype": ut, "model": model, "unit": r["Unit"], "usd_per_unit": float(r["PricePerUnit"]),
                    "begin_range": r.get("StartingRange") or "0", "end_range": r.get("EndingRange") or "Inf",
                    "description": r["PriceDescription"],
                    "service_tier": r.get("service_tier") or None, "inference_type": r.get("Inference Type") or None})
    return meta, out


def main(out_path):
    snap = {"region": "us-east-1", "retrieved_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "currency": "USD", "note": "OnDemand rows only; see snapshot_batch4.py for filters", "offers": {}}
    for offer, k in KEEP.items():
        url = BASE.format(offer=offer)
        text = urllib.request.urlopen(url, timeout=120).read().decode("utf-8")
        meta, rows = rows_from_csv(text, k["models"], k["pattern"])
        snap["offers"][offer] = {"version": meta.get("Version"), "published": meta.get("Publication Date"),
                                 "source": url, "rows": rows}
        print(f"{offer} {meta.get('Version')}: {len(rows)} rows")
    pathlib.Path(out_path).write_text(json.dumps(snap, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(pathlib.Path(__file__).resolve().parent.parent
                                                      / "common/pricing/batch4-us-east-1-2026-12-10.json"))
