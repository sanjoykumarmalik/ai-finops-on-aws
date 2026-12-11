#!/usr/bin/env python3
"""Build common/pricing/batch6-us-east-1-2026-12-10.json for Chapters 38 to 43 from the public Price List.

Offers (us-east-1 index.csv): AmazonBedrockAgentCore (consumption rows), AmazonS3 (S3 Vectors rows),
AmazonES (OpenSearch Serverless OCU and managed storage rows), AmazonRDS (Aurora PostgreSQL Serverless v2
and storage rows), AmazonBedrock (Titan Text Embeddings V2) AmazonBedrockFoundationModels (Rerank 3.5) and
AmazonStates (Step Functions Standard state transitions, Chapter 41).
Pass a directory holding the CSVs (named <Offer>.csv) or omit it to stream them from the Price List.
Status: [TESTED-OFFLINE]; ran on 2026-12-10.
"""
import csv
import io
import json
import pathlib
import re
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "common/pricing/batch6-us-east-1-2026-12-10.json"
URL = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{}/current/us-east-1/index.csv"
FILTERS = {
    "AmazonBedrockAgentCore": re.compile(r"^USE1-(Runtime|Gateway|Memory|Evaluations|Knowledge-Base|CodeInterpreter|"
                                         r"BrowserTool|Policy|WebSearchTool):Consumption-based|^USE1-Runtime:Committed"),
    "AmazonS3": re.compile(r"^Vectors-"),
    "AmazonES": re.compile(r"^USE1-(IndexingOCU|SearchOCU|StorageUsedIn(Hot|Warm|S3)ByteHour)$"),
    "AmazonRDS": re.compile(r"^Aurora:(ServerlessV2Usage|ServerlessV2IOOptimizedUsage|StorageUsage|StorageIOUsage|"
                            r"IO-OptimizedStorageUsage)$"),
    "AmazonBedrock": re.compile(r"^USE1-TitanEmbeddingV2-Text-input-tokens(-batch)?$"),
    "AmazonBedrockFoundationModels": re.compile(r"^USE1-MP:USE1_search_units-Units$"),
    "AmazonStates": re.compile(r"^USE1-StateTransition$"),          # Chapter 41: fixed-workflow alternative
}


def rows_from(lines, rx, keep_engine=None):
    it = iter(lines)
    meta = {}
    for _ in range(5):
        k, v = next(csv.reader([next(it)]))[:2]
        meta[k] = v
    out = []
    for r in csv.DictReader(it):
        ut = r.get("usageType", "")
        if r.get("TermType") != "OnDemand" or not rx.search(ut):
            continue
        if keep_engine and r.get("Database Engine") not in ("", keep_engine):
            continue
        out.append({"usagetype": ut, "unit": r["Unit"], "usd_per_unit": float(r["PricePerUnit"]),
                    "description": r["PriceDescription"], "begin_range": r["StartingRange"] or "0",
                    "end_range": r["EndingRange"] or "Inf", "model": r.get("Model") or None})
    dedup = {(x["usagetype"], x["begin_range"], x["model"]): x for x in out}
    return meta, sorted(dedup.values(), key=lambda x: (x["usagetype"], float(x["begin_range"])))


def open_lines(offer, src):
    if src:
        return open(pathlib.Path(src) / f"{offer}.csv", newline="")
    return io.TextIOWrapper(urllib.request.urlopen(URL.format(offer)), encoding="utf-8")


def main(src=None, out=OUT):
    snap = {"region": "us-east-1", "retrieved_utc": "2026-12-10", "currency": "USD",
            "note": "Batch 6 (Chapters 38 to 43). OnDemand rows only.", "offers": {}}
    for offer, rx in FILTERS.items():
        with open_lines(offer, src) as f:
            meta, rows = rows_from(f, rx, "Aurora PostgreSQL" if offer == "AmazonRDS" else None)
        snap["offers"][offer] = {"version": meta["Version"], "source": URL.format(offer), "rows": rows}
    pathlib.Path(out).write_text(json.dumps(snap, indent=1))
    return {k: (v["version"], len(v["rows"])) for k, v in snap["offers"].items()}


if __name__ == "__main__":
    print(main(sys.argv[1] if len(sys.argv) > 1 else None))
