#!/usr/bin/env python3
"""Tenant-safe, cache-friendly Converse requests for CompanyASaaSProd extraction. Chapter 27.

Layout (system blocks, in order):
  1. shared instructions + field descriptions        same bytes for every tenant, no tenant data
  2. tenant context (supplier aliases, GL excerpt)    loaded by the request's tenant_id only
  3. cachePoint {type: default, ttl: 5m|1h}          only if the tenant's plan says cache and the
                                                     cumulative prefix meets the model's minimum
  then the invoice text as the user message (never cached).

Rules enforced here, because a cache is keyed on exact bytes:
  - No timestamps, request ids or per-request values before the cache point.
  - The tenant block is built from the tenant_id on the request and checked: it must carry that
    tenant's marker and no other tenant's marker. A wrong block is a data leak, cached or not;
    caching only makes it repeat.
  - ttl is sent only to models that support the 1-hour TTL (Claude models); other models reject it.
  - The prefix fingerprint (SHA-256 of the cached bytes) goes into requestMetadata, so Query 27.1
    can count distinct prefixes per tenant: more than one per day means the prefix is drifting.

Status: [TESTED-OFFLINE]; [UNTESTED] live.
"""
import hashlib

MIN_CHECKPOINT = {"anthropic.claude-haiku-4-5": 4096, "anthropic.claude-haiku-5-5": 512,
                  "anthropic.claude-sonnet-5-5": 512, "amazon.nova-lite": 1000}
TTL_MODELS = ("anthropic.claude",)


class TenantContextError(Exception):
    pass


def _family(model_id):
    base = model_id.split(".", 1)[1] if model_id.split(".", 1)[0] in ("us", "eu", "apac", "global", "jp", "au") else model_id
    for k in MIN_CHECKPOINT:
        if base.startswith(k):
            return k
    raise KeyError(model_id)


def tenant_block(tenant_id, store, all_tenants):
    text = store[tenant_id]
    marker = f"[tenant:{tenant_id}]"
    if not text.startswith(marker):
        raise TenantContextError(f"context for {tenant_id} lacks its marker")
    others = [t for t in all_tenants if t != tenant_id and f"[tenant:{t}]" in text]
    if others:
        raise TenantContextError(f"context for {tenant_id} contains {others}")
    return text


def build(model_id, shared_text, shared_tokens, tenant_id, tenant_text, tenant_tokens, ttl, document_text, meta=None):
    """ttl: None (do not cache), '5m' or '1h'. Token counts come from CountTokens (Chapter 26)."""
    fam = _family(model_id)
    system = [{"text": shared_text}, {"text": tenant_text}]
    cached = ttl is not None and shared_tokens + tenant_tokens >= MIN_CHECKPOINT[fam]
    if cached:
        cp = {"type": "default"}
        if ttl == "1h" and fam.startswith(TTL_MODELS):
            cp["ttl"] = "1h"
        system.append({"cachePoint": cp})
    fp = hashlib.sha256((shared_text + "\x00" + tenant_text).encode()).hexdigest()[:16]
    md = {**(meta or {}), "tenant_id": tenant_id, "prefix_fp": fp, "cache": (ttl if cached else "none")}
    return {"modelId": model_id, "system": system,
            "messages": [{"role": "user", "content": [{"text": document_text}]}],
            "requestMetadata": md}
