#!/usr/bin/env python3
"""Instrumented Amazon Bedrock Converse call: one OpenTelemetry span, one EMF
record, and request metadata, all carrying the same tenant context.

Chapter 11, Lab 11.1.

Context flows in OpenTelemetry *baggage* (set once at the edge with
`tenant_context(...)`), so every downstream call sees the same tenant_id, plan,
feature and outcome_type without passing them through every function.

Three destinations, three cardinality budgets (Section 11.4):
  span attributes      gen_ai.* (OTel GenAI semantic conventions, status
                       "Development") + app.* tenant context. Any cardinality.
  EMF metric record    Dimensions Feature, Plan, Model ONLY. tenant_id and
                       trace_id are EMF properties: searchable in Logs Insights,
                       never billable custom metrics.
  requestMetadata      tenant_id, plan, feature, outcome_type, trace_id, into
                       Bedrock model invocation logs, which Chapter 12 joins
                       to the bill.

Token accounting: Bedrock's Converse `usage.inputTokens` EXCLUDES cache reads
and writes (botocore 1.44.22 TokenUsage has separate cacheReadInputTokens and
cacheWriteInputTokens). The OTel convention says gen_ai.usage.input_tokens
"SHOULD include cached tokens". This module therefore sets
  gen_ai.usage.input_tokens = inputTokens + cacheReadInputTokens + cacheWriteInputTokens
and keeps the three billable components separate in app.bedrock.* attributes and
in the EMF record, because they have three different prices.

Status: [TESTED-OFFLINE] with botocore Stubber and the OpenTelemetry SDK
in-memory exporter (test_ch11.py). Live execution [UNTESTED].
"""
import json
import sys
import time
from contextlib import contextmanager

from opentelemetry import baggage, context, trace
from opentelemetry.trace import SpanKind, Status, StatusCode

CONTEXT_KEYS = ("tenant_id", "plan", "feature", "outcome_type")
EMF_NAMESPACE = "CompanyASaaSProd/GenAI"
EMF_DIMENSIONS = [["Feature", "Plan", "Model"]]
EMF_METRICS = ("Calls", "InputTokens", "OutputTokens", "CacheReadInputTokens",
               "CacheWriteInputTokens", "LatencyMs", "Errors")

tracer = trace.get_tracer("companyasaasprod.ai-gateway", "1.0.0")


@contextmanager
def tenant_context(**values):
    """Attach tenant context as OTel baggage for the duration of a request."""
    missing = [k for k in CONTEXT_KEYS if not values.get(k)]
    if missing:
        raise ValueError(f"missing tenant context: {missing}")
    ctx = context.get_current()
    for k in CONTEXT_KEYS:
        ctx = baggage.set_baggage(k, str(values[k]), ctx)
    token = context.attach(ctx)
    try:
        yield
    finally:
        context.detach(token)


def xray_trace_id(span):
    """OTel 128-bit trace ID in AWS X-Ray format: 1-<8 hex epoch>-<24 hex>."""
    h = format(span.get_span_context().trace_id, "032x")
    return f"1-{h[:8]}-{h[8:]}"


def model_label(model_id):
    """Low-cardinality metric label: strip Region prefix, ARN and version."""
    m = model_id.rsplit("/", 1)[-1]
    for p in ("us.", "eu.", "apac.", "global."):
        if m.startswith(p):
            m = m[len(p):]
    return m.split(":")[0]


def emf_record(*, feature, plan, model, usage, latency_ms, error, tenant_id, trace_id,
               request_id, ts_ms=None):
    return {
        "_aws": {"Timestamp": ts_ms if ts_ms is not None else int(time.time() * 1000),
                 "CloudWatchMetrics": [{
                     "Namespace": EMF_NAMESPACE, "Dimensions": EMF_DIMENSIONS,
                     "Metrics": [{"Name": m, "Unit": "Milliseconds" if m == "LatencyMs" else "Count"}
                                 for m in EMF_METRICS]}]},
        "Feature": feature, "Plan": plan, "Model": model,
        "Calls": 1,
        "InputTokens": usage.get("inputTokens", 0),
        "OutputTokens": usage.get("outputTokens", 0),
        "CacheReadInputTokens": usage.get("cacheReadInputTokens", 0),
        "CacheWriteInputTokens": usage.get("cacheWriteInputTokens", 0),
        "LatencyMs": latency_ms, "Errors": 1 if error else 0,
        # properties: high cardinality, logs only
        "tenant_id": tenant_id, "trace_id": trace_id, "request_id": request_id,
        "error_type": error,
    }


def converse(brt, *, model_id, messages, system=None, max_tokens=1500, temperature=0,
             region="us-east-1", emf_stream=sys.stdout):
    ctx = {k: baggage.get_baggage(k) for k in CONTEXT_KEYS}
    if any(v is None for v in ctx.values()):
        raise RuntimeError("converse() called outside tenant_context(); refusing an unattributable call")
    label = model_label(model_id)
    with tracer.start_as_current_span(f"chat {model_id}", kind=SpanKind.CLIENT) as span:
        trace_id = xray_trace_id(span)
        span.set_attributes({
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": "aws.bedrock",
            "gen_ai.request.model": model_id,
            "gen_ai.request.max_tokens": max_tokens,
            "gen_ai.request.temperature": temperature,
            "server.address": f"bedrock-runtime.{region}.amazonaws.com",
            "server.port": 443,
            **{f"app.{k}": v for k, v in ctx.items()},
        })
        kw = {"modelId": model_id, "messages": messages,
              "inferenceConfig": {"maxTokens": max_tokens, "temperature": temperature},
              "requestMetadata": {"app": "companyasaasprod", **ctx, "trace_id": trace_id}}
        if system:
            kw["system"] = system
        t0 = time.monotonic()
        error, resp, usage, request_id = None, None, {}, None
        try:
            resp = brt.converse(**kw)
            usage = resp.get("usage", {})
            request_id = resp.get("ResponseMetadata", {}).get("RequestId")
            cached_r = usage.get("cacheReadInputTokens", 0)
            cached_w = usage.get("cacheWriteInputTokens", 0)
            span.set_attributes({
                "gen_ai.usage.input_tokens": usage.get("inputTokens", 0) + cached_r + cached_w,
                "gen_ai.usage.output_tokens": usage.get("outputTokens", 0),
                "gen_ai.response.finish_reasons": [resp.get("stopReason", "unknown")],
                "app.bedrock.input_tokens_uncached": usage.get("inputTokens", 0),
            })
            if cached_r:
                span.set_attribute("gen_ai.usage.cache_read.input_tokens", cached_r)
            if cached_w:
                span.set_attribute("gen_ai.usage.cache_write.input_tokens", cached_w)
            if request_id:
                span.set_attribute("aws.request_id", request_id)
            return resp
        except Exception as e:  # botocore ClientError carries the AWS error code
            error = getattr(e, "response", {}).get("Error", {}).get("Code") or type(e).__name__
            span.set_attribute("error.type", error)
            span.record_exception(e)
            span.set_status(Status(StatusCode.ERROR, error))
            raise
        finally:
            latency = int((time.monotonic() - t0) * 1000)
            emf_stream.write(json.dumps(emf_record(
                feature=ctx["feature"], plan=ctx["plan"], model=label, usage=usage,
                latency_ms=latency, error=error, tenant_id=ctx["tenant_id"],
                trace_id=trace_id, request_id=request_id), separators=(",", ":")) + "\n")


def main():
    import argparse
    import boto3
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor

    ap = argparse.ArgumentParser(description="One instrumented Converse call (Lab 11.1)")
    ap.add_argument("--model-id", default="us.amazon.nova-lite-v1:0")
    ap.add_argument("--tenant-id", default="t-companyd")
    ap.add_argument("--plan", default="starter")
    ap.add_argument("--feature", default="assistant")
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    brt = boto3.client("bedrock-runtime", region_name=a.region)
    with tenant_context(tenant_id=a.tenant_id, plan=a.plan, feature=a.feature,
                        outcome_type="policy_question_answered"):
        converse(brt, model_id=a.model_id, region=a.region,
                 messages=[{"role": "user", "content": [{"text": "In one sentence: what is a three-way match?"}]}],
                 max_tokens=200)


if __name__ == "__main__":
    main()
