# Chapter 38. The Cost Anatomy of RAG

> **Field decision.** Which RAG stage dominates our cost per answered question?

## 38.1 Six stages, one outcome

CompanyASaaSProd's AP policy assistant answers questions such as "What is the approval limit for a new vendor?" from each tenant's own policies. Its outcome is `policy_question_answered`: an answer that is grounded in the tenant's documents and judged correct ([Chapter 2](02-defining-successful-outcomes.md)). It handles 180,000 questions a month, and 86 percent of them end in an answered question [ILLUSTRATIVE; [Chapter 43](43-evaluation-economics.md) shows how the share is measured]. That is 154,800 outcomes.

Every answer passes through six stages, and each stage bills differently:

| Stage | What runs | How it bills |
|---|---|---|
| **Ingest** | Re-embedding changed documents (3 percent of 60,000 a month, [Chapter 16](16-embedding-pipeline-economics.md)) | Embedding tokens |
| **Store** | The vector store behind Bedrock Knowledge Bases: an OpenSearch Serverless classic vector collection | Capacity hours (OCUs) plus storage, whether or not anyone asks a question |
| **Query** | Embedding the question | Embedding tokens |
| **Rerank** | Cohere Rerank 3.5 on the top 20 retrieved chunks | Per query (up to 100 chunks) |
| **Generate** | Nova Lite with the top 5 chunks, about 3,050 input and 300 output tokens | Tokens |
| **Guard** | The [Chapter 30](30-guardrails-security-controls-and-their-cost.md) guardrail: content and denied-topic checks, contextual grounding | Text units per policy |

**Formula 38.1.**

```
cost per answered question = Σ stage cost per month / answered questions per month
```

Unanswered questions add cost to the numerator but not to the denominator. That is deliberate: a retrieval change that answers more questions lowers CPSO even when it costs more per question.

## 38.2 The prices

All prices are us-east-1, 2026-12-10, from the AWS Price List [MEASURED]:

| Item | Price | Source |
|---|---|---|
| Titan Text Embeddings V2 | USD 0.02 per million tokens | AmazonBedrock offer 20261204184017 |
| Cohere Rerank 3.5 | USD 2.00 per 1,000 queries | AmazonBedrockFoundationModels offer 20261208131252 |
| OpenSearch Serverless OCU (indexing or search) | USD 0.24 per OCU-hour | AmazonES offer 20261209041111 |
| OpenSearch Serverless managed storage | USD 0.024 per GB-month | Same |
| Nova Lite | USD 0.06 input, USD 0.24 output, per million tokens | AmazonBedrock offer 20261204184017 |
| Guardrails | Per policy per 1,000-character text unit | [Chapter 30](30-guardrails-security-controls-and-their-cost.md) |

A classic OpenSearch Serverless collection with redundancy needs at least 2 OCUs for the first collection: 1 for indexing and 1 for search. That is the minimum whether the collection serves one question an hour or a hundred a second [MEASURED: Amazon OpenSearch Service pricing page, retrieved 2026-12-10].

## 38.3 Worked example: CompanyASaaSProd's assistant

[`rag_anatomy.py`](../ch38-rag-anatomy/rag_anatomy.py) prices each stage from the `batch4` and `batch6` price snapshots and the shared profile in [`common/companyasaasprod_rag.py`](../common/companyasaasprod_rag.py).

```bash
python3 ch38-rag-anatomy/rag_anatomy.py
```

```
Policy assistant, 180,000 questions/month, 154,800 answered; us-east-1 2026-12-10. Volumes [ILLUSTRATIVE].

  rerank (Rerank 3.5, top 20)                     $   360.00   33.3%  $  2.326 per 1K answered
  store (OpenSearch Serverless OCUs + storage)    $   350.44   32.4%  $  2.264 per 1K answered
  guard (Chapter 30 guardrails)                   $   324.00   30.0%  $  2.093 per 1K answered
  generate (Nova Lite)                            $    45.90    4.2%  $  0.297 per 1K answered
  query (question embeddings)                     $     0.14    0.0%  $  0.001 per 1K answered
  ingest (refresh embeddings)                     $     0.12    0.0%  $  0.001 per 1K answered
  total                                           $ 1,080.61  100.0%  CPSO $0.00698 per answered question
```

The total, USD 1,081 a month, matches the placeholder that [Chapter 5](05-how-aws-bills-ai.md) put in CompanyASaaSProd's November bill (USD 1,080). Now each part of it has a source.

Three stages each take about a third of the cost: reranking, the vector store and guardrails. The language model, which most teams look at first, is 4 percent. Embeddings, the subject of most RAG cost advice, round to zero. [Chapter 16](16-embedding-pipeline-economics.md) reached the same conclusion from the other direction.

Each of the three large stages has a different cost driver, and so a different lever:

- **Rerank** is per question and does not depend on how many chunks are reranked, up to 100. Its lever is *whether* to rerank. [Chapter 40](40-retrieval-quality-versus-cost.md) reranks only when retrieval is uncertain.
- **Store** is fixed capacity. Its lever is the store itself and its minimum ([Chapter 39](39-vector-store-economics.md)).
- **Guard** is per question but scales with the context length, because contextual grounding counts the source text: 5 chunks of 512 tokens are about 10 text units of 12. Its lever is the number of chunks in the context ([Chapter 40](40-retrieval-quality-versus-cost.md)), not the guardrail itself, which [Chapter 30](30-guardrails-security-controls-and-their-cost.md) decided to keep.

### The same design at other volumes

The output continues:

```
  Same design at other volumes (fixed store, everything else per question):
       18,000 questions: CPSO $0.02736; largest stage store 83%; store 83%
      180,000 questions: CPSO $0.00698; largest stage rerank 33%; store 32%
    1,800,000 questions: CPSO $0.00494; largest stage rerank 47%; store 5%
```

The answer to "which stage dominates" depends on volume. At a tenth of CompanyASaaSProd's volume, the vector store's minimum capacity is 83 percent of the cost. At ten times, it is 5 percent. The 1.8-million-question row assumes 2 OCUs still suffice; at that rate you would measure the OCUs, but the store would still be a small share. A RAG anatomy is therefore a statement about one workload at one volume. Re-run it when volume changes by a factor of three.

## 38.4 The decision

For CompanyASaaSProd at 180,000 questions a month, no single stage dominates. Rerank, store and guard each carry a third of the cost, and generation is a rounding error. That shapes the next two chapters:

1. **[Chapter 39](39-vector-store-economics.md) challenges the store.** USD 350 a month of fixed capacity for a 1.7 GB index is the largest *fixed* cost in the assistant, and the most likely to be wrong for the corpus size.
2. **[Chapter 40](40-retrieval-quality-versus-cost.md) challenges the rerank and the context.** Fewer chunks lower both generation and grounding units. Conditional reranking cuts the largest variable stage. Both must be checked against answer quality, because an unanswered question costs more than any stage.
3. **No one tunes the generation model for cost.** At USD 46 a month, even a free model would move CPSO by 4 percent. A model change for the assistant is a quality decision.

The answer to the field decision: **at CompanyASaaSProd's volume, the three stages that are not the language model dominate: reranking, the vector store's minimum capacity and grounding checks.** Measure your own anatomy before choosing what to optimize, because the ranking changes with volume.

## 38.5 Find the stages in the bill

Query 38.1 groups the assistant's CUR lines into stages by product and usage type. It filters on the `feature` tag, which CompanyASaaSProd puts on the OpenSearch Serverless collection group and the guardrail and passes as a session tag for Bedrock calls ([Chapter 9](09-tagging-strategy.md)).

```sql
-- excerpt; full query in ch38-rag-anatomy/sql/38-01-rag-cost-by-stage.sql
SELECT CASE
         WHEN line_item_usage_type LIKE '%TitanEmbedding%'                                  THEN 'embed (ingest + query)'
         WHEN line_item_product_code = 'AmazonES' AND line_item_usage_type LIKE '%OCU%'     THEN 'store (OCU)'
         WHEN line_item_usage_type LIKE '%search_units%'                                    THEN 'rerank'
         WHEN line_item_usage_type LIKE '%Guardrail%'                                       THEN 'guard'
         WHEN line_item_usage_type LIKE '%-tokens%'                                         THEN 'generate'
         ... END AS stage,
       ROUND(SUM(line_item_unblended_cost), 2) AS cost_usd
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND COALESCE(element_at(tags, 'resourceTags/feature'), element_at(tags, 'iamPrincipal/feature')) = 'assistant'
GROUP BY 1 ORDER BY cost_usd DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

If the vector store is shared with another feature, Query 38.1 cannot split it. Allocate its fixed cost with [Chapter 44](44-allocating-shared-platform-costs.md)'s drivers, and do not let a shared store's minimum land entirely on whichever feature happens to carry the tag.

## 38.6 Lab 38.1: Trace one question through every stage

### Prerequisites

- A Bedrock knowledge base over an OpenSearch Serverless vector collection, with a `tenant` metadata field, in us-east-1.
- The [Chapter 30](30-guardrails-security-controls-and-their-cost.md) assistant guardrail (`guardrail-assistant.yaml`) and access to Cohere Rerank 3.5 and Nova Lite.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch38-rag-anatomy/iam-policy-lab-38-1.json`](../ch38-rag-anatomy/iam-policy-lab-38-1.json) allows `bedrock:Retrieve` on one knowledge base, `bedrock:Rerank` and `bedrock:InvokeModel` on Rerank 3.5 and Nova Lite (and its `us.` inference profile), and `bedrock:ApplyGuardrail` on one guardrail. Replace `KB_ID` and `GUARDRAIL_ID`.

### Execution

```bash
python3 ch38-rag-anatomy/rag_trace.py --kb KB_ID --guardrail GUARDRAIL_ID --tenant t-companyc \
  "What is the approval limit for a new vendor?"
```

[`rag_trace.py`](../ch38-rag-anatomy/rag_trace.py) retrieves the top 20 chunks for the tenant with Bedrock reranking to the top 5, generates an answer with `Converse`, and applies the guardrail to the answer with the chunks as grounding source. It prints the billable units each API reports. Multiply them by `rag_anatomy.prices()` to price one question from real usage, not from the profile.

Status: [`rag_anatomy.py`](../ch38-rag-anatomy/rag_anatomy.py), [`rag_trace.py`](../ch38-rag-anatomy/rag_trace.py) and [`snapshot_batch6.py`](../ch38-rag-anatomy/snapshot_batch6.py) [TESTED-OFFLINE] with botocore Stubber, which validates every request against the API model; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
{
  "reranked_chunks": 5,
  "rerank_queries": 1,
  "input_tokens": 3050,
  "output_tokens": 120,
  "guardrail_action": "NONE",
  "grounding_units": 12,
  "content_units": 1
}
```

### Cost exposure

One traced question costs about USD 0.007. The OpenSearch Serverless collection costs USD 0.48 an hour at its 2-OCU minimum while it exists. If you created it for this lab, that is the cost that matters.

### Cleanup

Delete the knowledge base and the OpenSearch Serverless collection if you created them for the lab. Keep the guardrail if [Chapter 30](30-guardrails-security-controls-and-their-cost.md)'s lab created it for production use.

## 38.7 Verification checklist

- [ ] The assistant's monthly cost is split into the six stages, from the bill (Query 38.1), not from a design document.
- [ ] CPSO uses answered questions, not questions asked, as its denominator.
- [ ] Each large stage is labeled fixed or per-question, with its lever named.
- [ ] The anatomy is re-run whenever question volume changes by a factor of three or the store changes.
- [ ] A shared vector store's fixed cost is allocated by an explicit rule, not by tag accident.
