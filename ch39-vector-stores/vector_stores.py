#!/usr/bin/env python3
"""Vector store cost at a given corpus size and query rate. Chapter 39.

Stores (all as the vector store behind, or instead of, Bedrock Knowledge Bases):
  oss_classic   OpenSearch Serverless classic vector collection: OCU-hours (minimum 1 indexing + 1 search OCU
                with redundancy), more search OCUs for memory (HNSW graph in RAM, 6 GiB per OCU) or query rate
  s3_vectors    S3 Vectors: storage + PUT bytes + $2.50 per million queries + query processing by index size
                (tiered per index: first 100K vectors, 100K-10M, above 10M) + returned bytes above 512 KB/query
  aurora_pgv    Aurora PostgreSQL Serverless v2 + pgvector (HNSW): ACU-hours sized to keep the index in memory
                (2 GiB per ACU), storage and I/O
  managed_kb    Bedrock Managed Knowledge Base: USD 5 per GB of raw data per month + USD 1 per 1,000 Retrieve
                calls; parsing, embeddings and a managed reranker are included at no extra charge
Formula 39.1: monthly = fixed(corpus) + per_query(corpus) x queries. Rerank is added for stores that do not
include one (Chapter 38), so the comparison is like for like.
Prices: batch6 snapshot [MEASURED]. Capacity rules of thumb (graph overhead, QPS per OCU or ACU): [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import argparse
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
import companyasaasprod_rag as lr  # noqa: E402
from tiered_prices import BATCH6, Tiers  # noqa: E402

HOURS = 730
GRAPH_OVERHEAD = 1.5            # HNSW graph + vectors in memory vs raw vector bytes [ILLUSTRATIVE]
QPS_PER_SEARCH_OCU = 25         # sustained queries/s one search OCU serves at this index size [ILLUSTRATIVE]
QPS_PER_ACU = 10                # pgvector HNSW queries/s per ACU when the index is in memory [ILLUSTRATIVE]
PEAK = 3.3
TOP_K, RESULT_BYTES = 20, 256   # returned results per query (keys + metadata), billed at >= 256 bytes each


def bytes_per_vector(c=lr.CORPUS):
    return c["dims"] * 4 + c["metadata_bytes"] + c["key_bytes"]


def prices(t=None):
    t = t or Tiers(BATCH6)
    s3 = lambda u: t.unit("AmazonS3", u)  # noqa: E731
    return {"ocu": t.unit("AmazonES", "USE1-SearchOCU"), "oss_gb": t.unit("AmazonES", "USE1-StorageUsedInS3ByteHour"),
            "s3v_gb": s3("Vectors-TimedStorage-ByteHrs"), "s3v_put_gb": s3("Vectors-Put-Bytes"),
            "s3v_query": s3("Vectors-Request-Tier3"), "s3v_returned_gb": s3("Vectors-Query-Returned-Bytes"),
            "s3v_tiers": [(100_000, s3("Vectors-Query-ProcessedBytes-Tier1")),
                          (10_000_000, s3("Vectors-Query-ProcessedBytes-Tier2")),
                          (float("inf"), s3("Vectors-Query-ProcessedBytes-Tier3"))],
            "acu": t.unit("AmazonRDS", "Aurora:ServerlessV2Usage"), "aurora_gb": t.unit("AmazonRDS", "Aurora:StorageUsage"),
            "aurora_io": t.unit("AmazonRDS", "Aurora:StorageIOUsage"),
            "kb_gb": t.unit("AmazonBedrockAgentCore", "USE1-Knowledge-Base:Consumption-based:Storage"),
            "kb_query": t.unit("AmazonBedrockAgentCore", "USE1-Knowledge-Base:Consumption-based:Retrieval"),
            "rerank": t.unit("AmazonBedrockFoundationModels", "USE1-MP:USE1_search_units-Units")}


def s3v_processing_per_query(p, vectors_in_index, bpv):
    cost, done = 0.0, 0
    for upper, price in p["s3v_tiers"]:
        n = max(0, min(vectors_in_index, upper) - done)
        cost += n * bpv / 1e9 * price
        done += n
        if done >= vectors_in_index:
            break
    return cost


def oss_classic(p, chunks, queries, bpv):
    mem_gib = chunks * bpv * GRAPH_OVERHEAD / 2**30
    peak_qps = queries / (HOURS * 3600) * PEAK
    search = max(1, math.ceil(mem_gib / 6), math.ceil(peak_qps / QPS_PER_SEARCH_OCU))
    indexing = max(1, math.ceil(mem_gib / 6))
    return {"usd": (search + indexing) * p["ocu"] * HOURS + chunks * bpv / 1e9 * p["oss_gb"],
            "fixed": True, "ocus": search + indexing, "rerank_included": False}


def s3_vectors(p, chunks, queries, bpv, monthly_change=0.03, indexes=1):
    gb = chunks * bpv / 1e9
    per_index = chunks / indexes
    returned_gb = max(0.0, TOP_K * max(RESULT_BYTES, 336) - 512 * 1024) / 1e9
    per_query = p["s3v_query"] + s3v_processing_per_query(p, per_index, bpv) + returned_gb * p["s3v_returned_gb"]
    return {"usd": gb * p["s3v_gb"] + gb * monthly_change * p["s3v_put_gb"] + queries * per_query,
            "per_query": per_query, "fixed": False, "rerank_included": False}


def aurora_pgvector(p, chunks, queries, bpv):
    mem_gib = chunks * bpv * GRAPH_OVERHEAD / 2**30 + 1.0           # + 1 GiB for PostgreSQL itself
    peak_qps = queries / (HOURS * 3600) * PEAK
    acu = max(0.5, math.ceil(mem_gib / 2 * 2) / 2, peak_qps / QPS_PER_ACU)
    io = queries * 2                                               # misses on a warm index [ILLUSTRATIVE]
    return {"usd": acu * p["acu"] * HOURS + chunks * bpv * 2 / 1e9 * p["aurora_gb"] + io * p["aurora_io"],
            "acu": acu, "fixed": True, "rerank_included": False}


def managed_kb(p, raw_gb, queries):
    return {"usd": raw_gb * p["kb_gb"] + queries * p["kb_query"], "fixed": False, "rerank_included": True}


def compare(p=None, chunks=None, queries=None, raw_gb=None, rerank_share=1.0):
    p = p or prices()
    c = lr.CORPUS
    chunks = chunks or c["chunks"]
    queries = lr.ASSISTANT["questions"] if queries is None else queries
    raw_gb = raw_gb if raw_gb is not None else c["raw_gb"] * chunks / c["chunks"]
    bpv = bytes_per_vector()
    rows = {"OpenSearch Serverless classic": oss_classic(p, chunks, queries, bpv),
            "S3 Vectors": s3_vectors(p, chunks, queries, bpv),
            "Aurora Serverless v2 + pgvector": aurora_pgvector(p, chunks, queries, bpv),
            "Bedrock Managed Knowledge Base": managed_kb(p, raw_gb, queries)}
    for r in rows.values():
        r["with_rerank"] = r["usd"] + (0.0 if r["rerank_included"] else queries * rerank_share * p["rerank"])
    return rows


def sweep(p=None, rerank_share=1.0):
    p = p or prices()
    out = {}
    for chunks in (42_000, 420_000, 4_200_000, 42_000_000):
        for q in (18_000, 180_000, 1_800_000, 18_000_000):
            rows = compare(p, chunks, q, rerank_share=rerank_share)
            out[(chunks, q)] = min(rows, key=lambda k: rows[k]["with_rerank"])
    return out


SHORT = {"OpenSearch Serverless classic": "OpenSearch", "S3 Vectors": "S3 Vectors",
         "Aurora Serverless v2 + pgvector": "Aurora", "Bedrock Managed Knowledge Base": "Managed KB"}


def rerank_breakeven(p=None, chunks=None, queries=None):
    """Formula 39.2: rerank share s* at which S3 Vectors + reranker costs the same as the managed KB."""
    p = p or prices()
    rows = compare(p, chunks, queries, rerank_share=0.0)
    q = queries or lr.ASSISTANT["questions"]
    return (rows["Bedrock Managed Knowledge Base"]["usd"] - rows["S3 Vectors"]["usd"]) / (q * p["rerank"])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    p = prices()
    rows = compare(p)
    if a.json:
        print(json.dumps(rows, indent=2))
        return rows
    c = lr.CORPUS
    print(f"{c['chunks']:,} chunks x {bytes_per_vector():,} bytes ({c['chunks'] * bytes_per_vector() / 1e9:.2f} GB), "
          f"{c['raw_gb']} GB raw, {lr.ASSISTANT['questions']:,} queries/month; us-east-1 2026-12-10.\n")
    print(f"  {'store':<34}{'store only':>12}{'+ rerank (all)':>16}  notes")
    for k, r in rows.items():
        note = (f"{r['ocus']} OCUs" if "ocus" in r else f"{r['acu']} ACU" if "acu" in r
                else f"${r['per_query'] * 1e6:.2f} per 1M queries" if "per_query" in r else "managed rerank included")
        print(f"  {k:<34}${r['usd']:>10,.2f}${r['with_rerank']:>14,.2f}  {note}")
    qs = (18_000, 180_000, 1_800_000, 18_000_000)
    for share in (1.0, 0.0):
        print(f"\n  Cheapest store, reranking {share:.0%} of queries, by corpus chunks (rows) x queries per month:")
        sw = sweep(p, share)
        print("    " + f"{'chunks':>12}" + "".join(f"{q:>14,}" for q in qs))
        for chunks in (42_000, 420_000, 4_200_000, 42_000_000):
            print("    " + f"{chunks:>12,}" + "".join(f"{SHORT[sw[(chunks, q)]]:>14}" for q in qs))
    s_star = rerank_breakeven(p)
    print(f"\n  Formula 39.2: S3 Vectors + Rerank 3.5 beats the managed knowledge base below a rerank share of {s_star:.1%}")
    return rows


if __name__ == "__main__":
    main()
