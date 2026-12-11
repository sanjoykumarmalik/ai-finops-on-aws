#!/usr/bin/env python3
"""Lab 38.1: trace one question through the assistant and record the billable units of each stage.

  retrieve   bedrock-agent-runtime Retrieve, top 20 with Bedrock reranking (Rerank 3.5) to the top 5
  generate   bedrock-runtime Converse on Nova Lite with the 5 chunks as context
  guard      ApplyGuardrail on the answer with the sources (contextual grounding)
The units come back from the APIs: chunk count and reranked results, Converse usage tokens, and guardrail
usage units. Multiply by the snapshot prices (rag_anatomy.prices()) for the per-question cost.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import argparse
import json

import boto3

RERANK_ARN = "arn:aws:bedrock:us-east-1::foundation-model/cohere.rerank-v3-5:0"
MODEL = "us.amazon.nova-lite-v1:0"


def retrieve(agent_rt, kb_id, tenant, question, k=20, keep=5):
    r = agent_rt.retrieve(knowledgeBaseId=kb_id, retrievalQuery={"text": question}, retrievalConfiguration={
        "vectorSearchConfiguration": {
            "numberOfResults": k,
            "filter": {"equals": {"key": "tenant", "value": tenant}},
            "rerankingConfiguration": {"type": "BEDROCK_RERANKING_MODEL", "bedrockRerankingConfiguration": {
                "numberOfRerankedResults": keep, "modelConfiguration": {"modelArn": RERANK_ARN}}}}})
    return [x["content"]["text"] for x in r["retrievalResults"]]


def generate(brt, question, chunks, tenant):
    context = "\n\n".join(f"<source>{c}</source>" for c in chunks)
    r = brt.converse(modelId=MODEL, system=[{"text": "Answer only from the sources. Say 'not in policy' otherwise."}],
                     messages=[{"role": "user", "content": [{"text": f"{context}\n\nQuestion: {question}"}]}],
                     inferenceConfig={"maxTokens": 400},
                     requestMetadata={"app": "companyasaasprod", "feature": "assistant", "tenant": tenant})
    return r["output"]["message"]["content"][0]["text"], r["usage"]


def guard(brt, guardrail_id, version, question, answer, chunks):
    r = brt.apply_guardrail(guardrailIdentifier=guardrail_id, guardrailVersion=version, source="OUTPUT", content=[
        {"text": {"text": "\n".join(chunks), "qualifiers": ["grounding_source"]}},
        {"text": {"text": question, "qualifiers": ["query"]}},
        {"text": {"text": answer, "qualifiers": ["guard_content"]}}])
    return r["action"], r["usage"]


def trace(agent_rt, brt, kb_id, guardrail_id, version, tenant, question):
    chunks = retrieve(agent_rt, kb_id, tenant, question)
    answer, usage = generate(brt, question, chunks, tenant)
    action, gusage = guard(brt, guardrail_id, version, question, answer, chunks)
    return {"reranked_chunks": len(chunks), "rerank_queries": 1, "input_tokens": usage["inputTokens"],
            "output_tokens": usage["outputTokens"], "guardrail_action": action,
            "grounding_units": gusage.get("contextualGroundingPolicyUnits", 0),
            "content_units": gusage.get("contentPolicyUnits", 0)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb", required=True)
    ap.add_argument("--guardrail", required=True)
    ap.add_argument("--version", default="1")
    ap.add_argument("--tenant", default="t-companyc")
    ap.add_argument("question")
    a = ap.parse_args()
    print(json.dumps(trace(boto3.client("bedrock-agent-runtime", region_name="us-east-1"),
                           boto3.client("bedrock-runtime", region_name="us-east-1"),
                           a.kb, a.guardrail, a.version, a.tenant, a.question), indent=2))
