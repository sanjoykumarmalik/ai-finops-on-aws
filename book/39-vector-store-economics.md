# Chapter 39. Vector Store Economics

> **Field decision.** Which vector store minimizes cost at our corpus size and query rate?

## 39.1 Fixed or variable

[Chapter 38](38-the-cost-anatomy-of-rag.md) found that CompanyASaaSProd pays USD 350 a month for the policy assistant's vector store: two OpenSearch Serverless OCUs that run whether or not anyone asks a question. The index they hold is 1.86 GB.

A vector store's bill has the same shape as any other: a fixed part that depends on corpus size and capacity, and a variable part per query.

**Formula 39.1.**

```
monthly store cost = fixed(corpus) + per_query(corpus) × queries
```

The four stores CompanyASaaSProd can put behind its knowledge base sit at different points on that line [MEASURED prices: AWS Price List, us-east-1, 2026-12-10]:

| Store | Fixed part | Variable part |
|---|---|---|
| **OpenSearch Serverless (classic collection)** | OCU-hours at USD 0.24; at least 1 indexing and 1 search OCU with redundancy; each OCU has 6 GiB of memory | None until the OCUs are full |
| **Amazon S3 Vectors** | Storage USD 0.06 per GB-month; writes USD 0.20 per GB (each PUT billed at 128 KB or more) | USD 2.50 per million queries, plus query processing by index size: USD 0.004 per TB for the first 100,000 vectors in the index, USD 0.002 per TB up to 10 million, USD 0.0004 per TB above; returned data over 512 KB per query at USD 0.01 per GB |
| **Aurora PostgreSQL Serverless v2 with pgvector** | ACU-hours at USD 0.12 (2 GiB of memory per ACU); storage USD 0.10 per GB-month | I/O at USD 0.20 per million requests |
| **Bedrock Managed Knowledge Base** | USD 5.00 per GB of raw data per month | USD 1.00 per 1,000 `Retrieve` calls; parsing, embeddings and a managed reranker at no extra charge |

The managed knowledge base is a different kind of product. It replaces the embedding model, the vector store and the reranker. A fair comparison must therefore add the reranker to the other three. [Chapter 38](38-the-cost-anatomy-of-rag.md) priced it at USD 2.00 per 1,000 queries.

## 39.2 Worked example: CompanyASaaSProd's 420,000 chunks

Each chunk is a 1,024-dimension float32 vector (4,096 bytes), 300 bytes of metadata and a 36-byte key: 4,432 bytes, 1.86 GB in all ([Chapter 16](16-embedding-pipeline-economics.md)). The source documents take 18 GB [ILLUSTRATIVE]. [`vector_stores.py`](../ch39-vector-stores/vector_stores.py) sizes each store for this corpus and 180,000 queries a month. It keeps the HNSW graph in memory at 1.5 times the vector bytes and assumes sustained query rates per OCU and per ACU [both ILLUSTRATIVE].

```bash
python3 ch39-vector-stores/vector_stores.py
```

```
420,000 chunks x 4,432 bytes (1.86 GB), 18.0 GB raw, 180,000 queries/month; us-east-1 2026-12-10.

  store                               store only  + rerank (all)  notes
  OpenSearch Serverless classic     $    350.44$        710.44  2 OCUs
  S3 Vectors                        $      1.38$        361.38  $7.00 per 1M queries
  Aurora Serverless v2 + pgvector   $    175.64$        535.64  2.0 ACU
  Bedrock Managed Knowledge Base    $    270.00$        270.00  managed rerank included
```

As a store alone, S3 Vectors costs USD 1.38 a month, which is 250 times less than OpenSearch Serverless at its minimum. Its whole bill is variable: USD 7.00 per million queries at this index size, of which USD 2.50 is the request fee and USD 4.50 is processing of the 420,000 vectors.

Once reranking is included, the ranking changes. The managed knowledge base, with its reranker included, is the cheapest at USD 270. S3 Vectors with Rerank 3.5 on every query is USD 361.

### The answer depends on corpus size, query rate and reranking

The script then sweeps corpus size and query rate:

```
  Cheapest store, reranking 100% of queries, by corpus chunks (rows) x queries per month:
          chunks        18,000       180,000     1,800,000    18,000,000
          42,000    Managed KB    Managed KB    Managed KB    Managed KB
         420,000    S3 Vectors    Managed KB    Managed KB    Managed KB
       4,200,000    S3 Vectors    S3 Vectors    Managed KB    Managed KB
      42,000,000    S3 Vectors    S3 Vectors    S3 Vectors    Managed KB

  Cheapest store, reranking 0% of queries, by corpus chunks (rows) x queries per month:
          chunks        18,000       180,000     1,800,000    18,000,000
          42,000    S3 Vectors    S3 Vectors    S3 Vectors    S3 Vectors
         420,000    S3 Vectors    S3 Vectors    S3 Vectors    S3 Vectors
       4,200,000    S3 Vectors    S3 Vectors    S3 Vectors    S3 Vectors
      42,000,000    S3 Vectors    S3 Vectors    S3 Vectors    S3 Vectors

  Formula 39.2: S3 Vectors + Rerank 3.5 beats the managed knowledge base below a rerank share of 74.6%
```

Three things follow:

- **On cost alone, a provisioned store never wins in this range.** OpenSearch Serverless and Aurora earn their place on other grounds: latency in the tens of milliseconds, hybrid (keyword plus vector) search, or a database CompanyASaaSProd already runs for something else. If you need those, price them as requirements, not as the default.
- **The managed knowledge base wins when you rerank every query,** because its reranker is free. Its storage is priced on *raw* data, so a corpus of large source files with little text (scanned PDFs, slides) makes it expensive per useful chunk.
- **Reranking decides between the two cheapest options.** **Formula 39.2** gives the break-even rerank share:

```
s* = (managed KB cost − S3 Vectors cost) / (queries × rerank price per query)
   = (270.00 − 1.38) / (180,000 × 0.002) = 74.6%
```

If CompanyASaaSProd reranks fewer than three questions in four, S3 Vectors plus a reranker is cheaper. [Chapter 40](40-retrieval-quality-versus-cost.md) decides that share from answer quality.

## 39.3 Constraints that are not on the price list

Before moving, CompanyASaaSProd checked the constraints that could rule out S3 Vectors [MEASURED: Amazon S3 User Guide, "Limitations and restrictions" and "Using S3 Vectors with Amazon Bedrock Knowledge Bases," retrieved 2026-12-10]:

- **Search type.** With Bedrock Knowledge Bases, S3 Vectors supports semantic search but not hybrid search. CompanyASaaSProd's assistant uses semantic search only today.
- **Metadata.** Knowledge Bases can attach up to 1 KB of custom metadata and 35 keys per vector. CompanyASaaSProd uses `tenant`, `document_id` and `effective_date`, well under the limit. Hierarchical chunking with very large parents can exceed metadata limits; CompanyASaaSProd uses fixed-size chunks.
- **Vector type.** Floating-point only. Binary embeddings, which [Chapter 16](16-embedding-pipeline-economics.md) considered and rejected, are not supported.
- **Scale.** Up to 10,000 indexes per vector bucket and 2 billion vectors per index; top-k up to 10,000. CompanyASaaSProd uses one index with a `tenant` filter.
- **Latency.** The limits page publishes no latency figure. Lab 39.1 measures p50 and p95 for CompanyASaaSProd's index. The assistant's budget for retrieval is 500 ms of a 3-second answer.

Tenant isolation is a design choice with a cost effect. Query processing is billed on the size of the *index* queried. One index per tenant (415 indexes) would make each query process only that tenant's vectors and cut processing by more than 90 percent. It would also give the strongest isolation. But the Bedrock knowledge base uses one index, so per-tenant indexes mean CompanyASaaSProd's own retrieval code. At USD 0.81 a month of processing, that is not worth building for cost. It may be worth building for isolation, which is a security decision ([Chapter 52](52-security-and-compliance-costs.md)).

## 39.4 The decision

CompanyASaaSProd moves the knowledge base's vector store from OpenSearch Serverless to S3 Vectors, with one index and a `tenant` metadata filter. The store's cost goes from USD 350.44 to USD 1.38 a month. The assistant's total from [Chapter 38](38-the-cost-anatomy-of-rag.md) falls from USD 1,081 to USD 732, and CPSO from USD 0.00698 to USD 0.00473 per answered question, with no change to retrieval quality, since the same vectors and the same reranker are used. The move goes live only if Lab 39.1's p95 latency fits the 500 ms retrieval budget.

The managed knowledge base stays on the table. If [Chapter 40](40-retrieval-quality-versus-cost.md) concludes that more than 74.6 percent of questions need reranking, it becomes the cheaper design. It would also need its own quality evaluation ([Chapter 43](43-evaluation-economics.md)), because its managed reranker is not Rerank 3.5.

The answer to the field decision: **at 420,000 chunks and 180,000 queries a month, a pay-per-query store beats any provisioned store by two orders of magnitude, and the choice between S3 Vectors and the managed knowledge base turns on how often you rerank.**

## 39.5 Watch the store's unit cost

Query 39.1 reports each store family's monthly cost and cost per 1,000 queries. Query counts come from the retriever's own counter, because CloudWatch metrics for the stores do not split by feature.

```sql
-- excerpt; full query in ch39-vector-stores/sql/39-01-vector-store-cost-per-query.sql
SELECT c.store, ROUND(c.cost_usd, 2) AS cost_usd, q.queries,
       ROUND(1000 * c.cost_usd / NULLIF(q.queries, 0), 4) AS usd_per_1k_queries
FROM cost c LEFT JOIN ${queries_table} q ON q.store = c.store AND q.billing_period = '${period}'
WHERE c.store IS NOT NULL ORDER BY cost_usd DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

On S3 Vectors, `usd_per_1k_queries` rises as the index grows. Re-run [`vector_stores.py`](../ch39-vector-stores/vector_stores.py) when the corpus doubles. On a provisioned store, it falls as queries grow, until the store needs more capacity.

## 39.6 Lab 39.1: Measure S3 Vectors latency and cost per query

### Prerequisites

- Python 3.11+ and boto3 with the `s3vectors` client, in us-east-1.

### Least-privilege permissions

[`ch39-vector-stores/iam-policy-lab-39-1.json`](../ch39-vector-stores/iam-policy-lab-39-1.json) allows bucket, index, put, get and query actions only on the vector bucket `companyasaasprod-policy-vectors-lab` and its indexes.

### Execution

```bash
python3 ch39-vector-stores/s3v_lab.py --n 5000 --queries 200
python3 ch39-vector-stores/vector_stores.py
```

[`s3v_lab.py`](../ch39-vector-stores/s3v_lab.py) creates a vector bucket and a 1,024-dimension cosine index, loads 5,000 random vectors across five tenants in batches of 500 (each PUT is billed at 128 KB or more, so batching matters), and times 200 filtered top-20 queries. Replace the random vectors with real embeddings from [Chapter 16](16-embedding-pipeline-economics.md) to measure what your users will see.

Status: [`vector_stores.py`](../ch39-vector-stores/vector_stores.py) and [`s3v_lab.py`](../ch39-vector-stores/s3v_lab.py) [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
PutVectors calls: 10
p50 92 ms, p95 168 ms over 200 queries
```

### Cost exposure

Storing 5,000 vectors (22 MB) costs under USD 0.01 a month. Ten PUTs of 2.2 MB cost USD 0.004. Two hundred queries cost USD 0.0005. The lab costs less than one cent.

### Cleanup

```bash
python3 ch39-vector-stores/s3v_lab.py --delete
```

## 39.7 Verification checklist

- [ ] The vector store's cost is split into fixed and per-query parts, with the corpus size and query rate it was sized for.
- [ ] The comparison includes the reranker for every store that does not include one.
- [ ] Constraints (search type, metadata limits, vector type, latency) were checked before cost.
- [ ] p95 retrieval latency on the chosen store was measured with real embeddings and a tenant filter.
- [ ] [`vector_stores.py`](../ch39-vector-stores/vector_stores.py) is re-run when the corpus or the query rate changes by a factor of three.
