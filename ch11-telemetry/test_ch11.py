import io
import json

import boto3
import pytest
from botocore.stub import ANY, Stubber
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

import cardinality_cost
import genai_telemetry as gt

KW = dict(region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
EXPORTER = InMemorySpanExporter()
_provider = TracerProvider()
_provider.add_span_processor(SimpleSpanProcessor(EXPORTER))
trace.set_tracer_provider(_provider)

RESP = {"output": {"message": {"role": "assistant", "content": [{"text": "ok"}]}},
        "stopReason": "end_turn", "metrics": {"latencyMs": 812},
        "usage": {"inputTokens": 1200, "outputTokens": 90, "totalTokens": 3290,
                  "cacheReadInputTokens": 2000, "cacheWriteInputTokens": 0}}


def _call(brt, out):
    with gt.tenant_context(tenant_id="t-companyd", plan="starter", feature="assistant",
                           outcome_type="policy_question_answered"):
        return gt.converse(brt, model_id="us.amazon.nova-lite-v1:0", max_tokens=200,
                           messages=[{"role": "user", "content": [{"text": "hi"}]}], emf_stream=out)


def test_span_emf_and_metadata_agree():
    EXPORTER.clear()
    brt = boto3.client("bedrock-runtime", **KW)
    out = io.StringIO()
    with Stubber(brt) as s:
        s.add_response("converse", RESP, {"modelId": "us.amazon.nova-lite-v1:0", "messages": ANY,
                                          "inferenceConfig": ANY, "requestMetadata": ANY})
        _call(brt, out)
    span = EXPORTER.get_finished_spans()[0]
    a = span.attributes
    assert span.name == "chat us.amazon.nova-lite-v1:0"
    assert a["gen_ai.provider.name"] == "aws.bedrock"
    assert a["gen_ai.usage.input_tokens"] == 3200          # includes cache reads (OTel convention)
    assert a["app.bedrock.input_tokens_uncached"] == 1200  # billed at the full input rate
    assert a["gen_ai.usage.cache_read.input_tokens"] == 2000
    assert a["app.tenant_id"] == "t-companyd"
    rec = json.loads(out.getvalue())
    assert rec["_aws"]["CloudWatchMetrics"][0]["Dimensions"] == [["Feature", "Plan", "Model"]]
    assert rec["Model"] == "amazon.nova-lite-v1" and rec["tenant_id"] == "t-companyd"
    assert rec["trace_id"] == gt.xray_trace_id(span)
    # tenant_id must never be a dimension
    dims = {d for ds in rec["_aws"]["CloudWatchMetrics"][0]["Dimensions"] for d in ds}
    assert "tenant_id" not in dims and "trace_id" not in dims
    print("EMF bytes", len(out.getvalue()))
    assert len(out.getvalue()) < 800 - 40   # EMF_BYTES (a real request_id adds ~38 bytes) assumption in cardinality_cost.py


def test_request_metadata_carries_trace():
    brt = boto3.client("bedrock-runtime", **KW)
    seen = {}

    def capture(params, **_):
        seen.update(params.get("requestMetadata", {}))
    brt.meta.events.register("provide-client-params.bedrock-runtime.Converse", capture)
    with Stubber(brt) as s:
        s.add_response("converse", RESP)
        _call(brt, io.StringIO())
    assert seen["tenant_id"] == "t-companyd" and seen["trace_id"].startswith("1-")
    assert len(seen) <= 16 and all(len(v) <= 256 for v in seen.values())


def test_error_is_recorded_and_emitted():
    EXPORTER.clear()
    brt = boto3.client("bedrock-runtime", **KW)
    out = io.StringIO()
    with Stubber(brt) as s:
        s.add_client_error("converse", service_error_code="ThrottlingException", http_status_code=429)
        with pytest.raises(Exception):
            _call(brt, out)
    assert EXPORTER.get_finished_spans()[0].attributes["error.type"] == "ThrottlingException"
    assert json.loads(out.getvalue())["Errors"] == 1


def test_refuses_unattributed_call():
    with pytest.raises(RuntimeError):
        gt.converse(boto3.client("bedrock-runtime", **KW), model_id="m", messages=[])


def test_cardinality_tiers():
    assert cardinality_cost.metric_month_cost(10_000) == pytest.approx(3_000)
    assert cardinality_cost.metric_month_cost(20_000) == pytest.approx(4_000)
    designs, emf, otel = cardinality_cost.companyasaasprod_designs()
    a, b, c = (usd for _, _, usd in designs)
    assert a < 25 and b > 20 * a and c > 5 * b and emf[1] < 1
