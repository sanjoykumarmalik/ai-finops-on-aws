# Chapter 40. Retrieval Quality versus Cost

> **Field decision.** What is the smallest context that meets our answer-quality SLO?

## 40.1 Four knobs, two bills

After [Chapter 39](39-vector-store-economics.md), the policy assistant costs USD 732 a month, or USD 4.06 per 1,000 questions. Almost all of it now moves with four retrieval knobs:

- **Chunk size.** How many tokens each indexed chunk holds (today 512).
- **k.** How many chunks go into the prompt (today 5).
- **Reranking.** Whether Rerank 3.5 reorders the top 20 before the top k are kept (today: every question).
- **Context length.** The product of the first two: k × chunk tokens (today 2,560).

Context length is billed twice. Nova Lite charges for every input token. The guardrail's contextual grounding check charges per 1,000 characters of source text ([Chapter 30](30-guardrails-security-controls-and-their-cost.md)). Reranking is billed per question, whatever k is. So the cheapest retrieval is a short context without a reranker, and the question is how much quality that costs.

**Formula 40.1.**

```
cost per question = store query + question embedding + rerank share × rerank price
                  + (system + question + k × chunk) × input price + answer × output price
                  + guardrail units(k × chunk)
CPSO              = cost per question / answer quality
```

The **answer-quality SLO** is the share of questions answered correctly and grounded in the tenant's policies. CompanyASaaSProd sets it at 0.86, today's measured level ([Chapter 38](38-the-cost-anatomy-of-rag.md)). A configuration that costs less but answers fewer questions does not meet the SLO, however good its CPSO looks.

## 40.2 Measuring quality before cost

The quality side cannot be computed from a price list. It needs a labeled evaluation set: real questions, each with the chunk or chunks that contain its answer. CompanyASaaSProd's set has 1,200 questions sampled across tenants [ILLUSTRATIVE; [Chapter 43](43-evaluation-economics.md) explains the sample size]. Two measurements come from it:

- **Retrieval hit rate:** the share of questions for which every needed chunk is in the context. Lab 40.1 measures it with `Retrieve` calls only, at no generation cost.
- **Answer quality:** the share answered correctly given that context, judged as in Chapter 43.

[`retrieval_tuning.py`](../ch40-retrieval-tuning/retrieval_tuning.py) stands in for both with a seeded simulation whose shape matches what CompanyASaaSProd sees [ILLUSTRATIVE]. Smaller chunks rank more sharply but split more answers across two chunks (30 percent at 256 tokens, 10 percent at 512). The reranker brings a needed chunk to the top 80 percent of the time. Longer contexts distract the model slightly: 1.2 points of accuracy per 1,000 context tokens. The simulation reproduces today's configuration at 0.869 against a measured 0.86. That is close enough to rank configurations, not to replace the measurement.

## 40.3 Worked example: 45 configurations

The script tries chunk sizes of 256, 512 and 1,024 tokens; k of 2, 3, 4, 5 and 8; and three rerank modes: none, all, and *gated*. Gated reranks only questions whose first-stage result is not confident, that is, whose top-1 score margin is small.

```bash
python3 ch40-retrieval-tuning/retrieval_tuning.py
```

```
Answer-quality SLO 0.86; S3 Vectors store (Chapter 39); simulated evaluation set [ILLUSTRATIVE].

  chunk  k rerank  context  quality  reranked   $/1K q  CPSO $/1K
    512  5    all    2,560    0.869      100%    4.063      4.676  baseline (Chapter 38)
  -- configurations meeting the SLO, cheapest CPSO first --
    256  8   none    2,048    0.873        0%    1.832      2.098
    256  5  gated    1,280    0.875       64%    2.758      3.151
    256  8  gated    2,048    0.907       63%    3.098      3.416
    256  3    all      768    0.865      100%    3.255      3.763
    256  4    all    1,024    0.888      100%    3.371      3.794
    256  5    all    1,280    0.899      100%    3.486      3.875
    256  8    all    2,048    0.915      100%    3.832      4.189
    512  5    all    2,560    0.869      100%    4.063      4.676
  -- smallest context meeting the SLO --
    256  3    all      768    0.865      100%    3.255      3.763
  -- 10 configurations with <= 1,024 context tokens miss the SLO, e.g. --
    256  4  gated    1,024    0.848       63%    2.629      3.102
    256  2    all      512    0.838      100%    3.140      3.745
    512  2    all    1,024    0.827      100%    3.371      4.075
```

What the grid shows:

- **The smallest context is not the cheapest.** Three 256-token chunks (768 tokens) meet the SLO, but only with a reranker on every question. The reranker costs USD 2.00 per 1,000 questions. That is more than the whole generation and grounding saving from the shorter context.
- **The cheapest configuration trades the reranker for recall.** Eight 256-token chunks with no reranker meet the SLO at 0.873, for USD 1.83 per 1,000 questions. Smaller chunks rank well enough on their own, and k = 8 covers the cases where the answer is in rank 4 to 8 or split across two chunks. Its context is 2,048 tokens, *shorter* than today's 2,560, so generation and grounding also cost less than today.
- **Gated reranking is the robust middle.** At 256 × 5 it reranks 64 percent of questions and reaches 0.875 for USD 2.76 per 1,000. That is a useful fallback if production quality comes in below the simulation.
- **Bigger chunks lose.** At 1,024 tokens, no configuration makes the top eight. Each chunk carries more irrelevant text into both the prompt and the grounding check.

## 40.4 The decision

CompanyASaaSProd re-chunks the knowledge base at 256 tokens, retrieves 8 chunks and stops reranking. Expected effects [ILLUSTRATIVE until the canary confirms them]:

| | Today ([Chapter 39](39-vector-store-economics.md)) | Chosen: 256 × 8, no rerank |
|---|---|---|
| Answer quality | 0.869 (simulated; 0.86 measured) | 0.873 |
| Cost per 1,000 questions | USD 4.06 | USD 1.83 |
| Monthly cost (180,000 questions) | USD 732 | USD 330 |
| CPSO per 1,000 answered | USD 4.68 | USD 2.10 |

The change is not free, but it is cheap. Re-embedding 215 million tokens with Titan V2 costs USD 4.30 ([Chapter 16](16-embedding-pipeline-economics.md)). The 256-token index has about twice the vectors, which adds about USD 0.80 a month of S3 Vectors query processing that the grid ignores. The quality margin is thin (0.873 against 0.86), so the rollout is a canary, not a switch:

1. Run the new configuration for 5 percent of questions for two weeks, with [Chapter 43](43-evaluation-economics.md)'s judge sampling both arms.
2. Promote it if its measured answer quality is at least 0.86 with the lower confidence bound above 0.85.
3. If not, fall back to 256 × 5 with gated reranking.

With no reranking, Formula 39.2 settles [Chapter 39](39-vector-store-economics.md)'s open question: S3 Vectors stays, and the managed knowledge base would cost more.

From [Chapter 38](38-the-cost-anatomy-of-rag.md) to here, the assistant went from USD 1,081 to USD 330 a month, and CPSO from USD 0.0070 to USD 0.0021 per answered question. Neither the model nor the guardrails changed.

The answer to the field decision: **the smallest context that meets the SLO is 768 tokens, but only with a reranker. The cheapest context that meets it is 2,048 tokens without one.** Optimize CPSO across all four knobs at once, not context length alone.

## 40.5 Prove it in production

Query 40.1 compares canary arms from the assistant's own daily counters (questions, judged-correct answers, tokens, rerank calls and grounding units), priced with parameters from `rag_anatomy.prices()`.

```sql
-- excerpt; full query in ch40-retrieval-tuning/sql/40-01-canary-quality-and-cost.sql
SELECT config, questions,
       ROUND(1.0 * answered / questions, 4)            AS answer_quality,
       ROUND(cost_usd, 2)                              AS cost_usd,
       ROUND(1000 * cost_usd / NULLIF(answered, 0), 4) AS usd_per_1k_answered
FROM arm ORDER BY usd_per_1k_answered;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

The `answered` column is an estimate: judged-correct samples scaled to all questions. Report its confidence interval with it ([Chapter 43](43-evaluation-economics.md)), and do not promote an arm whose interval reaches below the SLO.

## 40.6 Lab 40.1: Measure retrieval hit rate per configuration

### Prerequisites

- A Bedrock knowledge base (S3 Vectors, [Chapter 39](39-vector-store-economics.md)) and a labeled file of questions with the chunk ids that answer them.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch40-retrieval-tuning/iam-policy-lab-40-1.json`](../ch40-retrieval-tuning/iam-policy-lab-40-1.json) allows `bedrock:Retrieve` on one knowledge base and `bedrock:Rerank` on Rerank 3.5.

### Execution

```bash
python3 ch40-retrieval-tuning/eval_retrieval.py --kb KB_ID labeled-questions.json
```

For each of six configurations (k = 3, 5, 8, with and without reranking), the script retrieves for every labeled question and counts a hit when all needed chunks are in the top k. To compare chunk sizes, build a second knowledge base at 256 tokens and run the script against both. Replace the simulation's hit rates in [`retrieval_tuning.py`](../ch40-retrieval-tuning/retrieval_tuning.py) with your measurements.

Status: [`retrieval_tuning.py`](../ch40-retrieval-tuning/retrieval_tuning.py) and [`eval_retrieval.py`](../ch40-retrieval-tuning/eval_retrieval.py) [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
k=3 rerank=False: hit rate 0.712
k=3 rerank=True: hit rate 0.903
k=5 rerank=False: hit rate 0.811
k=5 rerank=True: hit rate 0.935
k=8 rerank=False: hit rate 0.889
k=8 rerank=True: hit rate 0.951
evaluation run cost about $7.25
```

### Cost exposure

With 1,200 labeled questions, each reranked configuration costs USD 2.40 in rerank fees and each run of six configurations about USD 7.25. A second knowledge base for 256-token chunks costs USD 4.30 to embed and pennies a month to store in S3 Vectors.

### Cleanup

Delete the second knowledge base and its vector index if the 256-token configuration is not adopted.

## 40.7 Verification checklist

- [ ] An answer-quality SLO is written down, and every retrieval change is judged against it before cost.
- [ ] The labeled evaluation set covers every plan tier and question type, and is refreshed when policies change.
- [ ] Chunk size, k, reranking and context length are tuned together, not one at a time.
- [ ] Retrieval changes roll out as canaries, with confidence intervals on answer quality.
- [ ] The vector store decision (Formula 39.2) is re-checked when the rerank share changes.
