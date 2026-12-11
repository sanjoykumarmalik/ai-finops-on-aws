#!/usr/bin/env python3
"""Lab 40.1: measure retrieval hit rate per configuration on CompanyASaaSProd's labeled questions.

A labeled question names the document chunks that contain its answer. For each configuration (k, rerank)
the script calls Retrieve and counts a hit when every needed chunk is in the context. Hit rate bounds answer
quality from above; Chapter 43's judge measures the rest. Retrieval-only evaluation costs one Retrieve (and
one rerank, when on) per question per configuration, with no generation tokens.
Labeled file: JSON list of {"question", "tenant", "chunk_ids": [...]}; chunk ids are the knowledge base's
x-amz-bedrock-kb-chunk-id metadata values.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import argparse
import json
import pathlib

import boto3

RERANK_ARN = "arn:aws:bedrock:us-east-1::foundation-model/cohere.rerank-v3-5:0"


def config_request(k, rerank, tenant):
    vsc = {"numberOfResults": 20 if rerank else k, "filter": {"equals": {"key": "tenant", "value": tenant}}}
    if rerank:
        vsc["rerankingConfiguration"] = {"type": "BEDROCK_RERANKING_MODEL", "bedrockRerankingConfiguration": {
            "numberOfRerankedResults": k, "modelConfiguration": {"modelArn": RERANK_ARN}}}
    return {"vectorSearchConfiguration": vsc}


def hit_rate(agent_rt, kb_id, labeled, k, rerank):
    hits = 0
    for item in labeled:
        r = agent_rt.retrieve(knowledgeBaseId=kb_id, retrievalQuery={"text": item["question"]},
                              retrievalConfiguration=config_request(k, rerank, item["tenant"]))
        got = {x.get("metadata", {}).get("x-amz-bedrock-kb-chunk-id") for x in r["retrievalResults"][:k]}
        hits += set(item["chunk_ids"]) <= got
    return hits / len(labeled)


def run_cost(n_questions, configs, rerank_price=0.002, retrieve_price=0.0000070):
    """USD for one evaluation run: store query per call (S3 Vectors, Chapter 39) + rerank where on."""
    return sum(n_questions * (retrieve_price + (rerank_price if rr else 0.0)) for _, rr in configs)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb", required=True)
    ap.add_argument("labeled")
    a = ap.parse_args()
    labeled = json.loads(pathlib.Path(a.labeled).read_text())
    art = boto3.client("bedrock-agent-runtime", region_name="us-east-1")
    configs = [(k, rr) for k in (3, 5, 8) for rr in (False, True)]
    for k, rr in configs:
        print(f"k={k} rerank={rr}: hit rate {hit_rate(art, a.kb, labeled, k, rr):.3f}")
    print(f"evaluation run cost about ${run_cost(len(labeled), configs):.2f}")
