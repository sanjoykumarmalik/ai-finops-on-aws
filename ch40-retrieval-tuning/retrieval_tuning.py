#!/usr/bin/env python3
"""The smallest context that meets the answer-quality SLO, and what it costs. Chapter 40.

Each configuration is (chunk tokens, chunks in context k, rerank mode). Answer quality is the share of
questions answered correctly and grounded (Chapter 38's outcome). It comes from a seeded simulation of an
evaluation set whose shape stands in for CompanyASaaSProd's labeled set [ILLUSTRATIVE; replace with Lab 40.1]:

  - an answer may need two chunks: 30% of questions at 256 tokens, 10% at 512, 3% at 1,024
  - the first-stage rank of each needed chunk is 1 + Exponential(mean 2.6, 3.6, 5.2 for 256, 512, 1,024 tokens)
  - the reranker (top 20) moves a needed chunk to the top with probability 0.80
  - 'gated' reranks only questions whose first-stage result is not confident (top-1 margin below threshold)
  - given the needed chunks, the model answers correctly with probability 0.95 - 0.012 per 1K context tokens
    (distraction), and 0.05 without them

Cost per question (Formula 40.1) = S3 Vectors query + question embedding + rerank (if run) + Nova Lite tokens
  + guardrail units, where generation and contextual grounding both grow with k x chunk tokens.
CPSO = cost per question / answer quality. SLO: answer quality >= 0.86 (Chapter 38 baseline).
Prices: batch4 and batch6 snapshots [MEASURED]. Status: [TESTED-OFFLINE].
"""
import argparse
import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch38-rag-anatomy"), str(ROOT / "ch39-vector-stores")]
import companyasaasprod_rag as lr  # noqa: E402
import rag_anatomy as ra  # noqa: E402
import vector_stores as vs  # noqa: E402

SLO = 0.86
N = 20_000
TWO_CHUNKS = {256: 0.30, 512: 0.10, 1024: 0.03}
RANK_MEAN = {256: 2.6, 512: 3.6, 1024: 5.2}
RERANK_HIT, CONFIDENT_IF_TOP, CONFIDENT_IF_NOT = 0.80, 0.80, 0.10


def simulate(chunk, k, rerank, n=N, seed=40):
    rng = random.Random(seed * 1000 + chunk + k)
    answered = reranked = 0
    ctx_tokens = k * chunk
    p_ok = 0.95 - 0.012 * ctx_tokens / 1000
    for _ in range(n):
        need = 2 if rng.random() < TWO_CHUNKS[chunk] else 1
        ranks = sorted(1 + int(rng.expovariate(1 / RANK_MEAN[chunk])) for _ in range(need))
        if need == 2 and ranks[0] == ranks[1]:
            ranks[1] += 1
        confident = rng.random() < (CONFIDENT_IF_TOP if ranks[0] == 1 else CONFIDENT_IF_NOT)
        do_rerank = rerank == "all" or (rerank == "gated" and not confident)
        if do_rerank:
            reranked += 1
            ranks = [j + 1 if (r <= 20 and rng.random() < RERANK_HIT) else r for j, r in enumerate(ranks)]
        hit = all(r <= k for r in ranks)
        if rng.random() < (p_ok if hit else 0.05):
            answered += 1
    return {"quality": answered / n, "rerank_share": reranked / n}


def cost_per_question(p, chunk, k, rerank_share, s3v_per_query):
    a = lr.ASSISTANT
    prompt = a["system_tokens"] + a["question_tokens"] + k * chunk
    return (s3v_per_query + a["question_tokens"] * p["embed"] + rerank_share * p["rerank"]
            + prompt * p["lite_in"] + a["answer_tokens"] * p["lite_out"] + ra.guard_per_question(p, k, chunk))


def grid(p=None):
    p = p or ra.prices()
    s3v = vs.s3_vectors(vs.prices(), lr.CORPUS["chunks"], lr.ASSISTANT["questions"], vs.bytes_per_vector())["per_query"]
    rows = []
    for chunk in (256, 512, 1024):
        for k in (2, 3, 4, 5, 8):
            for mode in ("none", "gated", "all"):
                s = simulate(chunk, k, mode)
                c = cost_per_question(p, chunk, k, s["rerank_share"], s3v)
                rows.append({"chunk": chunk, "k": k, "rerank": mode, "context_tokens": chunk * k, **s,
                             "cost_per_q": c, "cpso": c / s["quality"], "meets_slo": s["quality"] >= SLO})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = grid()
    base = next(r for r in rows if (r["chunk"], r["k"], r["rerank"]) == (512, 5, "all"))
    ok = sorted((r for r in rows if r["meets_slo"]), key=lambda r: r["cpso"])
    smallest = min(ok, key=lambda r: (r["context_tokens"], r["cpso"]))
    if a.json:
        print(json.dumps({"baseline": base, "best": ok[0], "smallest": smallest, "rows": rows}, indent=2))
        return rows
    print(f"Answer-quality SLO {SLO:.2f}; S3 Vectors store (Chapter 39); simulated evaluation set [ILLUSTRATIVE].\n")
    hdr = f"  {'chunk':>5} {'k':>2} {'rerank':>6} {'context':>8} {'quality':>8} {'reranked':>9} {'$/1K q':>8} {'CPSO $/1K':>10}"
    print(hdr)

    def line(r, tag=""):
        print(f"  {r['chunk']:>5} {r['k']:>2} {r['rerank']:>6} {r['context_tokens']:>8,} {r['quality']:>8.3f} "
              f"{r['rerank_share']:>9.0%} {r['cost_per_q'] * 1000:>8.3f} {r['cpso'] * 1000:>10.3f}  {tag}")
    line(base, "baseline (Chapter 38)")
    print("  -- configurations meeting the SLO, cheapest CPSO first --")
    for r in ok[:8]:
        line(r)
    print("  -- smallest context meeting the SLO --")
    line(smallest)
    fails = [r for r in rows if not r["meets_slo"] and r["context_tokens"] <= 1024]
    print(f"  -- {len(fails)} configurations with <= 1,024 context tokens miss the SLO, e.g. --")
    for r in sorted(fails, key=lambda r: -r["quality"])[:3]:
        line(r)
    return rows


if __name__ == "__main__":
    main()
