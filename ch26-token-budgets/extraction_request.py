#!/usr/bin/env python3
"""Build and send CompanyASaaSProd's extraction request inside its token budget. Chapter 26.

- Structured output: outputConfig.textFormat (type json_schema) enforces invoice_schema.json, so
  the prompt no longer carries the schema text. lint_schema() checks the documented limits first:
  every object sets additionalProperties false; no recursive or external $ref; no numeric or
  string-length constraints; at most 12 optional properties and 16 union-typed properties in total.
- maxTokens comes from token_budget.choose_max_tokens (Formula 26.3). A response that stops with
  stopReason "max_tokens" is incomplete JSON: retry ONCE with twice the cap and count it, because a
  rising truncation rate means the budget is stale.
- effort (outputConfig.effort) is passed only for models that use it (Claude Haiku 5.5 here).
- The first request with a new schema can take up to about 90 seconds while Bedrock compiles its
  grammar; compiled grammars are cached for 24 hours. Use a read timeout of at least 120 seconds
  and change the schema rarely.

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] live.
"""
import json
import pathlib

from botocore.config import Config

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = json.loads((HERE / "invoice_schema.json").read_text())
FORBIDDEN = {"minimum", "maximum", "multipleOf", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength"}
CLIENT_CONFIG = Config(read_timeout=120, retries={"mode": "standard", "max_attempts": 3})
INSTRUCTIONS = ("Extract the supplier invoice below. Use only values printed on the document. "
                "Omit a field that is not printed. Dates are ISO 8601; amounts are numbers without symbols.")
EFFORT_MODELS = {"anthropic.claude-haiku-5-5", "us.anthropic.claude-haiku-5-5"}


def lint_schema(schema):
    problems, optional, unions = [], 0, 0

    def walk(node, path):
        nonlocal optional, unions
        if not isinstance(node, dict):
            return
        for k in FORBIDDEN & node.keys():
            problems.append(f"{path}: '{k}' is not supported")
        if "$ref" in node:
            problems.append(f"{path}: $ref is not supported")
        if isinstance(node.get("type"), list) or "anyOf" in node:
            unions += 1
        if node.get("type") == "object":
            if node.get("additionalProperties") is not False:
                problems.append(f"{path}: object must set additionalProperties to false")
            props = node.get("properties", {})
            optional += len(set(props) - set(node.get("required", [])))
            for name, sub in props.items():
                walk(sub, f"{path}.{name}")
        if "items" in node:
            walk(node["items"], f"{path}[]")

    walk(schema, "$")
    if optional > 12:
        problems.append(f"{optional} optional properties (limit 12)")
    if unions > 16:
        problems.append(f"{unions} union-typed properties (limit 16)")
    return problems


def request(model_id, document_text, max_tokens, effort=None, meta=None):
    req = {"modelId": model_id,
           "system": [{"text": INSTRUCTIONS}],
           "messages": [{"role": "user", "content": [{"text": document_text}]}],
           "inferenceConfig": {"maxTokens": max_tokens, "temperature": 0},
           "outputConfig": {"textFormat": {"type": "json_schema", "structure": {"jsonSchema": {
               "schema": json.dumps(SCHEMA, separators=(",", ":")), "name": "companyasaasprod_invoice",
               "description": "CompanyASaaSProd supplier invoice"}}}}}
    if effort and model_id in EFFORT_MODELS:
        req["outputConfig"]["effort"] = effort
    if meta:
        req["requestMetadata"] = meta
    return req


def extract(br, model_id, document_text, max_tokens, effort=None, meta=None):
    """Returns (parsed JSON or None, usage list, truncated count)."""
    usages, truncated = [], 0
    for cap in (max_tokens, max_tokens * 2):
        r = br.converse(**request(model_id, document_text, cap, effort, meta))
        usages.append(r["usage"])
        if r["stopReason"] != "max_tokens":
            text = "".join(c.get("text", "") for c in r["output"]["message"]["content"])
            return json.loads(text), usages, truncated
        truncated += 1
    return None, usages, truncated
