"""Offline structure tests for Lab 2.1. Run: python3 -m pytest ch02-outcomes -q"""
import pytest

from outcome_emf import build_outcome_record, DIMENSIONS


def rec(status="Succeeded"):
    return build_outcome_record(
        tenant_id="t-companyd", plan="starter", invoice_id="inv-9", trace_id="1-a-b",
        model="nova-lite", status=status, latency_ms=3100, input_tokens=6000,
        output_tokens=800, attempts=2, sla_met=True, ts_ms=1)


def test_every_declared_metric_and_dimension_is_present():
    r = rec()
    directive = r["_aws"]["CloudWatchMetrics"][0]
    for m in directive["Metrics"]:
        assert isinstance(r[m["Name"]], (int, float))
    for dim in directive["Dimensions"][0]:
        assert isinstance(r[dim], str)


def test_tenant_is_not_a_dimension():
    assert all("tenant_id" not in d for d in DIMENSIONS)


def test_exactly_one_status():
    r = rec("HumanReviewed")
    assert r["Submitted"] == 1 and r["HumanReviewed"] == 1
    assert r["Succeeded"] == 0 and r["Failed"] == 0


def test_rejects_unknown_status():
    with pytest.raises(ValueError):
        rec("Escaped")   # escapes arrive later as a separate event (Section 2.4)
