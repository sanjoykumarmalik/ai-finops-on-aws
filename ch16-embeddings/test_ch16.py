import json

import boto3
import pytest
from botocore.stub import ANY, Stubber

import batch_embed
import embedding_cost as ec

KW = dict(region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")


def test_prices_and_batch_discount():
    t = ec.MODELS["titan-embed-text-v2"]
    assert t["on_demand"] == pytest.approx(0.02 / 1e6) and t["batch"] == pytest.approx(t["on_demand"] / 2)
    n = ec.MODELS["nova-multimodal-embeddings"]
    assert n["batch"] == pytest.approx(n["on_demand"] / 2)


def test_corpus_tokens_trivial_vs_engineering():
    one = ec.reembed_one_time("nova-multimodal-embeddings")
    assert one["tokens"] < 0.01 * one["engineering"]
    assert ec.reembed_breakeven(sum(one.values()), 12) < 0.05


def test_binary_vectors_32x_smaller():
    assert ec.vector_bytes(1024, "float32", meta=0) / ec.vector_bytes(1024, "binary", meta=0) == 32


def test_chunking_overlap_and_ids():
    text = "x" * 10_000
    ch = batch_embed.chunk_text(text, chunk_tokens=512, overlap=0.15)
    assert all(len(c) <= int(512 * 4.7) for c in ch) and sum(map(len, ch)) > len(text)
    recs = list(batch_embed.records([("doc1", text)], dims=256))
    assert recs[0]["modelInput"] == {"inputText": ch[0], "dimensions": 256, "normalize": True}
    assert len({r["recordId"] for r in recs}) == len(recs)


def test_submit_job_shape():
    s3, br = boto3.client("s3", **KW), boto3.client("bedrock", **KW)
    recs = list(batch_embed.records([("d", "policy text " * 500)]))
    with Stubber(s3) as s, Stubber(br) as b:
        s.add_response("put_object", {}, {"Bucket": "bkt", "Key": "embeddings/input/job1.jsonl", "Body": ANY})
        b.add_response("create_model_invocation_job", {"jobArn": "arn:aws:bedrock:us-east-1:222233334444:model-invocation-job/abc"},
                       {"jobName": "job1", "roleArn": "arn:aws:iam::222233334444:role/companyasaasprod-bedrock-batch",
                        "modelId": "amazon.titan-embed-text-v2:0", "inputDataConfig": ANY, "outputDataConfig": ANY, "tags": ANY})
        arn = batch_embed.submit(s3, br, recs, "bkt", "embeddings", "arn:aws:iam::222233334444:role/companyasaasprod-bedrock-batch", "job1")
    assert arn.endswith("/abc")
