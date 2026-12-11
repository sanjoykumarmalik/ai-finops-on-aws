#!/usr/bin/env python3
"""Lab 39.1: an S3 Vectors index for one tenant's policy chunks, with latency and cost per query measured.

create()   vector bucket + index (1024 dims, float32, cosine), tenant tag; 'source_text' non-filterable
load()     PutVectors in batches of up to 500 (each request is billed at >= 128 KB, so batch)
query()    QueryVectors top 20 with a tenant filter; returns results and wall-clock latency in ms
teardown() deletes index and bucket
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import argparse
import random
import time

import boto3

BUCKET, INDEX = "companyasaasprod-policy-vectors-lab", "policies"


def create(s3v, bucket=BUCKET, index=INDEX, dims=1024):
    s3v.create_vector_bucket(vectorBucketName=bucket)
    return s3v.create_index(vectorBucketName=bucket, indexName=index, dataType="float32", dimension=dims,
                            distanceMetric="cosine",
                            metadataConfiguration={"nonFilterableMetadataKeys": ["source_text"]})["indexArn"]


def batches(items, size=500):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def load(s3v, vectors, bucket=BUCKET, index=INDEX):
    """vectors: list of (key, [float], tenant, text). Returns the number of PutVectors calls."""
    calls = 0
    for b in batches(vectors):
        s3v.put_vectors(vectorBucketName=bucket, indexName=index, vectors=[
            {"key": k, "data": {"float32": v}, "metadata": {"tenant": t, "source_text": txt}} for k, v, t, txt in b])
        calls += 1
    return calls


def query(s3v, qvec, tenant, k=20, bucket=BUCKET, index=INDEX, clock=time.perf_counter):
    t0 = clock()
    r = s3v.query_vectors(vectorBucketName=bucket, indexName=index, topK=k, queryVector={"float32": qvec},
                          filter={"tenant": {"$eq": tenant}}, returnMetadata=True, returnDistance=True)
    return r["vectors"], (clock() - t0) * 1000


def teardown(s3v, bucket=BUCKET, index=INDEX):
    s3v.delete_index(vectorBucketName=bucket, indexName=index)
    s3v.delete_vector_bucket(vectorBucketName=bucket)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=5000)
    ap.add_argument("--queries", type=int, default=200)
    ap.add_argument("--delete", action="store_true")
    a = ap.parse_args()
    s3v = boto3.client("s3vectors", region_name="us-east-1")
    if a.delete:
        teardown(s3v)
        raise SystemExit(0)
    rnd = random.Random(39)
    create(s3v)
    vecs = [(f"c{i}", [rnd.gauss(0, 1) for _ in range(1024)], f"t-{i % 5}", "policy text ...") for i in range(a.n)]
    print("PutVectors calls:", load(s3v, vecs))
    lat = sorted(query(s3v, vecs[i][1], "t-1")[1] for i in range(a.queries))
    print(f"p50 {lat[len(lat) // 2]:.0f} ms, p95 {lat[int(len(lat) * 0.95)]:.0f} ms over {a.queries} queries")
