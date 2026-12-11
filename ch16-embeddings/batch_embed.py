#!/usr/bin/env python3
"""Chunk documents and submit them as one Amazon Bedrock batch inference job
for Titan Text Embeddings V2, at half the on-demand token price. Chapter 16, Lab 16.1.

Batch input is JSONL, one record per chunk: {"recordId": ..., "modelInput": {...}}.
The modelInput is the model's InvokeModel request body: for Titan Text Embeddings
V2, inputText (up to 8,192 tokens or 50,000 characters), dimensions (256, 512 or
1024) and normalize.
Chunk sizes are estimated at 4.7 characters per token, the average English ratio
the Bedrock user guide gives for Titan embeddings; count real tokens before
budgeting a large job.
Status: chunking and JSONL [TESTED-OFFLINE]; S3 and CreateModelInvocationJob
calls [TESTED-OFFLINE] with botocore Stubber; live [UNTESTED].
Check your account's batch inference quotas (records per job, input file size)
in Service Quotas before submitting.
"""
import argparse
import hashlib
import json
import pathlib

import boto3

CHARS_PER_TOKEN = 4.7
MODEL_ID = "amazon.titan-embed-text-v2:0"


def chunk_text(text, chunk_tokens=512, overlap=0.15):
    size = int(chunk_tokens * CHARS_PER_TOKEN)
    step = max(1, int(size * (1 - overlap)))
    out, i = [], 0
    while i < len(text):
        out.append(text[i:i + size])
        if i + size >= len(text):
            break
        i += step
    return out


def records(docs, dims=1024, chunk_tokens=512, overlap=0.15):
    """docs: iterable of (doc_id, text). recordId encodes doc and chunk; a content hash
    lets an incremental run skip unchanged chunks."""
    for doc_id, text in docs:
        for n, ch in enumerate(chunk_text(text, chunk_tokens, overlap)):
            h = hashlib.sha256(ch.encode()).hexdigest()[:16]
            yield {"recordId": f"{doc_id}#{n:04d}#{h}",
                   "modelInput": {"inputText": ch, "dimensions": dims, "normalize": True}}


def estimated_tokens(recs):
    return sum(len(r["modelInput"]["inputText"]) / CHARS_PER_TOKEN for r in recs)


def submit(s3, bedrock, recs, bucket, prefix, role_arn, job_name):
    body = "\n".join(json.dumps(r) for r in recs).encode()
    key = f"{prefix}/input/{job_name}.jsonl"
    s3.put_object(Bucket=bucket, Key=key, Body=body)
    r = bedrock.create_model_invocation_job(
        jobName=job_name, roleArn=role_arn, modelId=MODEL_ID,
        inputDataConfig={"s3InputDataConfig": {"s3Uri": f"s3://{bucket}/{key}", "s3InputFormat": "JSONL"}},
        outputDataConfig={"s3OutputDataConfig": {"s3Uri": f"s3://{bucket}/{prefix}/output/"}},
        tags=[{"key": "app", "value": "companyasaasprod"}, {"key": "feature", "value": "assistant"},
              {"key": "cost-pool", "value": "data"}])
    return r["jobArn"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="folder of .txt documents")
    ap.add_argument("--dims", type=int, default=1024, choices=(256, 512, 1024))
    ap.add_argument("--bucket")
    ap.add_argument("--prefix", default="embeddings")
    ap.add_argument("--role-arn")
    ap.add_argument("--job-name", default="companyasaasprod-policy-kb-embed")
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args()
    docs = [(p.stem, p.read_text()) for p in sorted(pathlib.Path(a.folder).glob("*.txt"))]
    recs = list(records(docs, a.dims))
    tok = estimated_tokens(recs)
    print(f"{len(docs)} documents, {len(recs)} chunks, ~{tok:,.0f} tokens, "
          f"~USD {tok * 0.01 / 1e6:.4f} batch / {tok * 0.02 / 1e6:.4f} on-demand")
    if a.bucket and a.role_arn:
        arn = submit(boto3.client("s3", region_name=a.region), boto3.client("bedrock", region_name=a.region),
                     recs, a.bucket, a.prefix, a.role_arn, a.job_name)
        print("jobArn:", arn)


if __name__ == "__main__":
    main()
