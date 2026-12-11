#!/usr/bin/env python3
"""Embedding pipeline economics for CompanyASaaSProd. Chapter 16.

Three questions:
  1. What does it cost to embed the policy-assistant corpus, keep it fresh, and
     embed queries, per model and per mode (on-demand vs batch)?
  2. What do vector dimensions and type cost in storage (S3 Vectors as the
     reference store; Chapter 39 compares stores)?
  3. When does re-embedding with a new model pay for itself?

Prices [MEASURED]: Price List 2026-12-10, us-east-1 (common/pricing/batch3-...json):
  Titan Text Embeddings V2: USD 0.02 / 1M tokens on-demand, 0.01 batch
  Amazon Nova Multimodal Embeddings (text): USD 0.135 / 1M on-demand, 0.0675 batch
  Cohere Embed English (AWS Marketplace): USD 0.10 / 1M input tokens
  S3 Vectors: USD 0.06 per GB-month storage, USD 0.20 per GB put
Corpus sizes, change rates, quality lift and value per answer [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "common"))
from tiered_prices import Tiers  # noqa: E402

T = Tiers()
MODELS = {
    "titan-embed-text-v2": {"on_demand": T.unit("AmazonBedrock", "USE1-TitanEmbeddingV2-Text-input-tokens"),
                            "batch": T.unit("AmazonBedrock", "USE1-TitanEmbeddingV2-Text-input-tokens-batch"),
                            "dims": (256, 512, 1024)},
    "nova-multimodal-embeddings": {"on_demand": T.unit("AmazonBedrock", "USE1-NovaMultiModalEmbeddings-input-tokens"),
                                   "batch": T.unit("AmazonBedrock", "USE1-NovaMultiModalEmbeddings-input-tokens-batch"),
                                   "dims": (256, 384, 1024, 3072)},
    "cohere-embed-english": {"on_demand": T.unit("AmazonBedrockFoundationModels", "USE1-MP:USE1_InputTokenCount-Units",
                                                 "Embed English"), "batch": None, "dims": (1024,)},
}
S3V_STORAGE = T.unit("AmazonS3", "Vectors-TimedStorage-ByteHrs")
S3V_PUT = T.unit("AmazonS3", "Vectors-Put-Bytes")

CORPUS = {  # policy assistant knowledge base, all tenants [ILLUSTRATIVE]
    "documents": 60_000, "tokens_per_doc": 3_000, "chunk_tokens": 512, "overlap": 0.15,
    "monthly_change": 0.03, "queries_per_month": 180_000, "tokens_per_query": 40,
    "metadata_bytes_per_vector": 300,
}


def chunks(c=CORPUS):
    step = c["chunk_tokens"] * (1 - c["overlap"])
    per_doc = max(1, math.ceil((c["tokens_per_doc"] - c["chunk_tokens"]) / step) + 1)
    return c["documents"] * per_doc, c["documents"] * per_doc * c["chunk_tokens"]


def vector_bytes(dims, dtype="float32", meta=CORPUS["metadata_bytes_per_vector"]):
    per = {"float32": 4, "float16": 2, "int8": 1, "binary": 1 / 8}[dtype]
    return dims * per + meta


def corpus_costs(model, mode="on_demand", c=CORPUS):
    price = MODELS[model][mode] or MODELS[model]["on_demand"]
    n_chunks, tokens = chunks(c)
    return {"chunks": n_chunks, "tokens": tokens,
            "initial": tokens * price,
            "monthly_refresh": tokens * c["monthly_change"] * price,
            "monthly_queries": c["queries_per_month"] * c["tokens_per_query"] * MODELS[model]["on_demand"]}


def storage_costs(dims, dtype="float32", c=CORPUS):
    n_chunks, _ = chunks(c)
    gb = n_chunks * vector_bytes(dims, dtype) / 1024 ** 3
    return {"gb": gb, "monthly_storage": gb * S3V_STORAGE, "full_put": gb * S3V_PUT}


def reembed_breakeven(one_time_cost, months, questions=CORPUS["queries_per_month"], value_per_answer=4.50):
    """Success-rate lift (percentage points) at which re-embedding pays back within `months`."""
    return one_time_cost / (questions * months * value_per_answer) * 100


def reembed_one_time(model, mode="batch", dims=1024, engineering_usd=3_600, evaluation_usd=400, dual_run_months=1):
    cc, sc = corpus_costs(model, mode), storage_costs(dims)
    return {"tokens": cc["initial"], "vector_put": sc["full_put"], "dual_index_storage": sc["monthly_storage"] * dual_run_months,
            "evaluation": evaluation_usd, "engineering": engineering_usd}


def main():
    n, tok = chunks()
    print(f"Policy-assistant corpus: {CORPUS['documents']:,} documents -> {n:,} chunks, {tok / 1e6:,.1f} M tokens to embed")
    print(f"{'model':28s}{'mode':10s}{'initial':>10s}{'refresh/mo':>12s}{'queries/mo':>12s}")
    for m, spec in MODELS.items():
        for mode in ("on_demand", "batch"):
            if spec[mode] is None:
                continue
            k = corpus_costs(m, mode)
            print(f"{m:28s}{mode:10s}{k['initial']:10.2f}{k['monthly_refresh']:12.2f}{k['monthly_queries']:12.2f}")
    print("\nVector storage in S3 Vectors (USD/month) and one full re-write (USD)")
    for dims, dt_ in ((1024, "float32"), (512, "float32"), (256, "float32"), (1024, "binary")):
        s = storage_costs(dims, dt_)
        print(f"  {dims:5d} {dt_:8s} {s['gb']:7.3f} GB   storage {s['monthly_storage']:6.3f}   put {s['full_put']:6.3f}")
    one = reembed_one_time("nova-multimodal-embeddings")
    total = sum(one.values())
    print(f"\nRe-embedding with Nova Multimodal Embeddings (batch): one-time USD {total:,.2f} "
          + ", ".join(f"{k} {v:,.2f}" for k, v in one.items()))
    for months in (1, 3, 12):
        print(f"  pays back in {months:2d} months if answer success rises by {reembed_breakeven(total, months):.3f} pp")


if __name__ == "__main__":
    main()
