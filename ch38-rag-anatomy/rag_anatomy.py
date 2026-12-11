#!/usr/bin/env python3
"""The cost of one answered policy question, stage by stage. Chapter 38.

CompanyASaaSProd's assistant today: Bedrock Knowledge Bases (self-managed) on an OpenSearch Serverless classic
vector collection (2 OCU minimum with redundancy), Titan Text Embeddings V2, Cohere Rerank 3.5 on the top 20,
Nova Lite generation with the top 5 chunks, and the Chapter 30 guardrails.

Stages (Formula 38.1, cost per answered question = sum of stage costs / answered questions):
  ingest     corpus refresh embeddings (3% a month) + vector writes
  store      vector store fixed capacity and storage
  query      question embedding + retrieval fees
  rerank     reranker queries
  generate   model tokens
  guard      guardrail units (input, output, contextual grounding)
Prices: batch4 (Nova Lite, guardrails) and batch6 (embeddings, rerank, OpenSearch Serverless) snapshots
[MEASURED]. Profiles: common/companyasaasprod_rag.py [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch30-guardrails")]
import guardrail_cost as gc  # noqa: E402
import companyasaasprod_rag as lr  # noqa: E402
from tiered_prices import BATCH4, BATCH6, Tiers  # noqa: E402

HOURS = 730
STORE = "store (OpenSearch Serverless OCUs + storage)"
CHARS_PER_TOKEN = 4


def prices():
    t4, t6 = Tiers(BATCH4), Tiers(BATCH6)
    return {
        "embed": t6.unit("AmazonBedrock", "USE1-TitanEmbeddingV2-Text-input-tokens"),
        "rerank": t6.unit("AmazonBedrockFoundationModels", "USE1-MP:USE1_search_units-Units"),
        "ocu_hour": t6.unit("AmazonES", "USE1-SearchOCU"),
        "oss_storage_gb": t6.unit("AmazonES", "USE1-StorageUsedInS3ByteHour"),
        "lite_in": t4.unit("AmazonBedrock", "USE1-NovaLite-input-tokens"),
        "lite_out": t4.unit("AmazonBedrock", "USE1-NovaLite-output-tokens"),
        "guard": gc.unit_prices(t4),
    }


def vector_gb(c=lr.CORPUS):
    return c["chunks"] * (c["dims"] * 4 + c["metadata_bytes"] + c["key_bytes"]) / 1e9


def guard_per_question(p, k=None, chunk=None):
    a = lr.ASSISTANT
    src_chars = lr.context_tokens(k, chunk) * CHARS_PER_TOKEN
    q, ans = a["question_tokens"] * CHARS_PER_TOKEN * 2, a["answer_tokens"] * CHARS_PER_TOKEN   # question ~300 chars
    return (gc.request_cost(p["guard"], ["content", "topic"], q)
            + gc.request_cost(p["guard"], ["content"], ans)
            + gc.request_cost(p["guard"], ["grounding"], src_chars + q + ans))


def anatomy(p=None, k=None, chunk=None, rerank=True, ocus=2.0, questions=None):
    p = p or prices()
    a, c = lr.ASSISTANT, lr.CORPUS
    n = questions or a["questions"]
    refresh_tokens = c["documents"] * c["monthly_change"] * c["tokens_per_doc"] * (1 + c["overlap"])
    stages = {
        "ingest (refresh embeddings)": refresh_tokens * p["embed"],
        "store (OpenSearch Serverless OCUs + storage)": ocus * p["ocu_hour"] * HOURS + vector_gb() * p["oss_storage_gb"],
        "query (question embeddings)": n * a["question_tokens"] * p["embed"],
        "rerank (Rerank 3.5, top 20)": n * p["rerank"] if rerank else 0.0,
        "generate (Nova Lite)": n * (lr.prompt_tokens(k, chunk) * p["lite_in"] + a["answer_tokens"] * p["lite_out"]),
        "guard (Chapter 30 guardrails)": n * guard_per_question(p, k, chunk),
    }
    total = sum(stages.values())
    answered = n * a["answered_share"]
    return {"stages": stages, "total": total, "answered": answered, "cpso": total / answered}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = anatomy()
    if a.json:
        print(json.dumps(r, indent=2))
        return r
    print(f"Policy assistant, {lr.ASSISTANT['questions']:,} questions/month, {r['answered']:,.0f} answered; "
          "us-east-1 2026-12-10. Volumes [ILLUSTRATIVE].\n")
    for k, v in sorted(r["stages"].items(), key=lambda kv: -kv[1]):
        print(f"  {k:<48}${v:>9,.2f}  {v / r['total']:>6.1%}  ${v / r['answered'] * 1000:>7.3f} per 1K answered")
    print(f"  {'total':<48}${r['total']:>9,.2f}  100.0%  CPSO ${r['cpso']:.5f} per answered question")
    print("\n  Same design at other volumes (fixed store, everything else per question):")
    for n in (18_000, 180_000, 1_800_000):
        v = anatomy(questions=n)
        top = max(v["stages"], key=v["stages"].get)
        print(f"    {n:>9,} questions: CPSO ${v['cpso']:.5f}; largest stage {top.split(' (')[0]} "
              f"{v['stages'][top] / v['total']:.0%}; store {v['stages'][STORE] / v['total']:.0%}")
    return r


if __name__ == "__main__":
    main()
