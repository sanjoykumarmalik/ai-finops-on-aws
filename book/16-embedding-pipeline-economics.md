# Chapter 16. Embedding Pipeline Economics

> **Field decision.** When does re-embedding pay for itself, and which embedding choices (model, mode, dimensions, type) are cost decisions at all?

## 16.1 The cheapest tokens you will buy

Embedding tokens are priced like a rounding error. In us-east-1 (Price List, 2026-12-10) [MEASURED]:

| Model | On-demand, per 1M input tokens | Batch inference | Output dimensions |
|---|---|---|---|
| Amazon Titan Text Embeddings V2 (`amazon.titan-embed-text-v2:0`) | USD 0.02 | USD 0.01 | 256, 512, 1,024 |
| Amazon Nova Multimodal Embeddings (`amazon.nova-2-multimodal-embeddings-v1:0`), text | USD 0.135 | USD 0.0675 | 256, 384, 1,024, 3,072 |
| Cohere Embed English (AWS Marketplace) | USD 0.10 | | 1,024 |

Compare that with [Chapter 3](03-ai-unit-economics.md): Claude Haiku 4.5 input tokens cost USD 1.10 per million, 55 times Titan V2 on-demand. A team that worries about embedding token cost is usually looking at the wrong line. The real costs of an embedding pipeline are the **vector store** that holds the output ([Chapter 39](39-vector-store-economics.md)), the **evaluation** that tells you whether a change helped ([Chapter 22](22-cost-of-experimentation-and-evaluation.md)), and the **engineering and dual running** when you change models. This chapter puts numbers on all four so you can see which ones matter.

## 16.2 CompanyASaaSProd's two embedding workloads

**The policy assistant's knowledge base** holds each tenant's AP policies, approval matrices, and vendor terms: 60,000 documents averaging 3,000 tokens [ILLUSTRATIVE]. It uses 512-token chunks with 15 percent overlap, so each document becomes 7 chunks: 420,000 chunks and 215 million tokens to embed. About 3 percent of documents change in a month. Users ask 180,000 questions a month at about 40 tokens each.

**Invoice similarity** (duplicate and fraud detection, [Chapter 17](17-data-quality-as-a-cost-lever.md)) would embed the first 1,500 tokens of every invoice: 1.8 billion tokens a month.

[`ch16-embeddings/embedding_cost.py`](../ch16-embeddings/embedding_cost.py) prices the knowledge base:

```
model                       mode         initial  refresh/mo  queries/mo
titan-embed-text-v2         on_demand       4.30        0.13        0.14
titan-embed-text-v2         batch           2.15        0.06        0.14
nova-multimodal-embeddings  on_demand      29.03        0.87        0.97
nova-multimodal-embeddings  batch          14.52        0.44        0.97
cohere-embed-english        on_demand      21.50        0.65        0.72
```

Embedding the whole corpus costs less than lunch. Invoice similarity is the only workload where model choice shows up on the bill: USD 36 a month with Titan V2 on-demand (USD 18 in batch) against USD 243 with Nova Multimodal Embeddings on-demand. Even that is under 2 percent of CompanyASaaSProd's monthly model spend. [Chapter 17](17-data-quality-as-a-cost-lever.md) shows that a MinHash near-duplicate check does the same job for a fraction of that again.

**Batch or on-demand.** Bedrock batch inference halves the token price for Titan V2 and Nova Multimodal Embeddings, and Titan V2 supports batch inference in us-east-1 (Amazon Bedrock User Guide, "Supported Regions and models for batch inference"). Batch jobs return results asynchronously and have per-job record and file quotas. Use batch for initial loads and re-embedding, and on-demand for incremental updates and queries. At CompanyASaaSProd's corpus size, batch saves USD 2 on a Titan load. That is not worth a day of pipeline work. On a 50-billion-token load, it is USD 500 for Titan and USD 3,375 for Nova, and it is worth it.

## 16.3 Dimensions and vector type are storage decisions

Vector storage scales with dimensions times bytes per dimension, plus metadata. In S3 Vectors (USD 0.06 per GB-month storage and USD 0.20 per GB written, Price List AmazonS3 offer 20261210021106), CompanyASaaSProd's 420,000 chunks with 300 bytes of metadata each cost:

```
   dims  type      size       storage/month   one full write
   1024  float32   1.720 GB   USD 0.103       USD 0.344
    512  float32   0.918 GB   USD 0.055       USD 0.184
    256  float32   0.518 GB   USD 0.031       USD 0.104
   1024  binary    0.167 GB   USD 0.010       USD 0.033
```

At this scale, dimensions do not matter for cost. They matter in two other places:

- **In a provisioned vector store,** memory per vector decides instance size or capacity units. A 4x reduction can move you down an instance size, which is a monthly saving measured in hundreds of dollars, not cents ([Chapter 39](39-vector-store-economics.md)).
- **At very large scale.** A billion vectors at 1,024 float32 dimensions is 4 TB before metadata. There, 256 dimensions or binary embeddings change the architecture.

Treat dimension reduction as a quality trade. Run the [Chapter 22](22-cost-of-experimentation-and-evaluation.md) retrieval evaluation at each candidate size, and choose the smallest size whose recall stays within your tolerance. Do not reduce dimensions to save USD 0.07 a month.

## 16.4 When re-embedding pays for itself

A new embedding model, a new chunking strategy, or a new dimension size means re-embedding the corpus. The token cost is trivial. The full one-time cost, for moving CompanyASaaSProd's knowledge base to Nova Multimodal Embeddings in batch [ILLUSTRATIVE except token and storage prices]:

| Item | USD |
|---|---|
| Embedding tokens (batch) | 14.52 |
| Writing 1.7 GB of new vectors | 0.34 |
| One month of the old and new index side by side | 0.10 |
| Evaluation runs ([Chapter 22](22-cost-of-experimentation-and-evaluation.md)) | 400 |
| Engineering: three days | 3,600 |
| **Total** | **4,015** |

What it buys: a higher share of policy questions answered without escalation. An escalated question costs CompanyASaaSProd six minutes of an AP specialist's time, USD 4.50. So:

```
(16.1) monthly value = questions × Δsuccess × value per answer
(16.2) break-even Δsuccess (percentage points) = one-time cost / (questions × months × value per answer) × 100
       = 4,015 / (180,000 × 12 × 4.50) × 100 = 0.041 pp over 12 months
       = 0.496 pp within one month
```

A lift of four-hundredths of a percentage point pays back within a year. Any measurable improvement in retrieval quality pays for re-embedding. **The decision is about quality risk, not cost.** Re-embed when your retrieval evaluation shows a lift that is statistically real ([Chapter 22](22-cost-of-experimentation-and-evaluation.md) sizes the test set for that). Do not re-embed on a vendor benchmark. A regression costs the same USD 4.50 per question in the other direction.

The decision changes in two cases:

- **The corpus is huge and the evaluation is cheap,** for example a hundred billion tokens of web content. Then tokens and writes dominate, and Formula 16.2 needs the real token count.
- **The store is provisioned and the new model needs more dimensions.** Moving from 1,024 to 3,072 dimensions triples memory. Add the monthly increase in the store's cost to the denominator side of the comparison, as a recurring cost against the recurring benefit.

## 16.5 Lab 16.1: Chunk, price, and submit a batch embedding job

**Status:** [`embedding_cost.py`](../ch16-embeddings/embedding_cost.py), [`batch_embed.py`](../ch16-embeddings/batch_embed.py) [TESTED-OFFLINE] (5 tests, botocore Stubber for S3 and `CreateModelInvocationJob`). Live batch job [UNTESTED].

### Prerequisites

- A folder of `.txt` documents you are allowed to process (the lab works with any public policy text).
- An S3 bucket in us-east-1, and a Bedrock batch service role, `companyasaasprod-bedrock-batch`. Its trust policy is [`batch-service-role-trust.json`](../ch16-embeddings/batch-service-role-trust.json) and its permissions are [`iam-policy-batch-service-role.json`](../ch16-embeddings/iam-policy-batch-service-role.json).

### Least-privilege permissions

For the operator, [`iam-policy-lab-16-1.json`](../ch16-embeddings/iam-policy-lab-16-1.json): `bedrock:CreateModelInvocationJob`, `GetModelInvocationJob`, `StopModelInvocationJob`, `TagResource` on batch jobs and the Titan V2 model; `iam:PassRole` for the batch role, only to `bedrock.amazonaws.com`; S3 read and write on the `embeddings/` prefix. The service role's trust policy pins `aws:SourceAccount` and the job ARN pattern.

### Execution

```bash
cd ch16-embeddings
python3 -m pytest -q
python3 embedding_cost.py                                      # Sections 16.2 to 16.4
python3 batch_embed.py ./policies --dims 1024                  # estimate only
python3 batch_embed.py ./policies --dims 1024 --bucket <bucket> \
--role-arn arn:aws:iam::<account>:role/companyasaasprod-bedrock-batch # submit
aws bedrock get-model-invocation-job --job-identifier <jobArn> --query status
```

### Expected output [SIMULATED OUTPUT]

```
120 documents, 840 chunks, ~430,212 tokens, ~USD 0.0043 batch / 0.0086 on-demand
jobArn: arn:aws:bedrock:us-east-1:222233334444:model-invocation-job/x1y2example
```

When the job completes, `embeddings/output/` holds a `.jsonl.out` file per input file, with one record per `recordId` holding the embedding, and a `manifest.json.out` with success and error counts.

### Cost exposure

Tokens at USD 0.01 per million. A 120-document job costs under USD 0.01. If your account's minimum records per batch job is larger than your sample, the job is rejected without charge; pad the sample or use on-demand `InvokeModel` for the lab.

### Cleanup

```bash
aws s3 rm s3://<bucket>/embeddings/ --recursive
```

## 16.6 Verification checklist

- [ ] Embedding cost is tracked per workload (knowledge base, queries, similarity), and you know which one is largest.
- [ ] Initial loads and re-embeddings use batch inference where the model supports it.
- [ ] Incremental refresh re-embeds only changed chunks (content hash in `recordId`).
- [ ] Dimension and vector-type choices were made with a retrieval evaluation, and with the vector store's capacity model, not with the S3 storage price.
- [ ] Every re-embedding proposal states its expected quality lift, the evaluation that measured it, and the break-even lift from Formula 16.2.
- [ ] Old indexes are deleted after the cut-over window.
