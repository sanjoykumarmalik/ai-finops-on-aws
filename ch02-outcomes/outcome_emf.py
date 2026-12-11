#!/usr/bin/env python3
"""Emit CompanyASaaSProd outcome events as CloudWatch Embedded Metric Format (EMF).

Chapter 2, Lab 2.1.

Design rule (Section 2.5): only LOW-cardinality fields become metric
dimensions (Service, Plan, OutcomeType, Model). Tenant ID, invoice ID and
trace ID are written as EMF *properties*: they are searchable with CloudWatch
Logs Insights but do not create billable custom metrics.

EMF specification:
  https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Embedded_Metric_Format_Specification.html

Status: [TESTED-OFFLINE] (test_outcome_emf.py validates structure).
In AWS Lambda, printing the JSON line to stdout is enough: Lambda ships it to
CloudWatch Logs, and CloudWatch extracts the metrics. Elsewhere, send the line
to the CloudWatch agent or to a log group with the
'x-amzn-logs-format: json/emf' header.
"""
import json
import sys
import time

NAMESPACE = "CompanyASaaSProd/Outcomes"
DIMENSIONS = [["Service", "Plan", "OutcomeType", "Model"]]

# Every outcome event increments exactly one of the status metrics, so that
# success rate = Succeeded / Submitted can be computed with metric math.
STATUS_METRICS = ("Submitted", "Succeeded", "HumanReviewed", "Failed")


def build_outcome_record(*, tenant_id, plan, invoice_id, trace_id, model,
                         status, latency_ms, input_tokens, output_tokens,
                         attempts, sla_met, outcome_type="invoice_posted",
                         service="extraction", ts_ms=None):
    if status not in ("Succeeded", "HumanReviewed", "Failed"):
        raise ValueError(f"unknown status {status}")
    metrics = {m: 0 for m in STATUS_METRICS}
    metrics["Submitted"] = 1
    metrics[status] = 1
    record = {
        "_aws": {
            "Timestamp": ts_ms if ts_ms is not None else int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": NAMESPACE,
                "Dimensions": DIMENSIONS,
                "Metrics": (
                    [{"Name": m, "Unit": "Count"} for m in STATUS_METRICS]
                    + [{"Name": "LatencyMs", "Unit": "Milliseconds"},
                       {"Name": "InputTokens", "Unit": "Count"},
                       {"Name": "OutputTokens", "Unit": "Count"},
                       {"Name": "SlaMet", "Unit": "Count"}]
                ),
            }],
        },
        # dimensions (low cardinality)
        "Service": service,
        "Plan": plan,
        "OutcomeType": outcome_type,
        "Model": model,
        # metric values
        **metrics,
        "LatencyMs": latency_ms,
        "InputTokens": input_tokens,
        "OutputTokens": output_tokens,
        "SlaMet": 1 if sla_met else 0,
        # properties (high cardinality, logs only)
        "tenant_id": tenant_id,
        "invoice_id": invoice_id,
        "trace_id": trace_id,
        "attempts": attempts,
        "status": status,
    }
    return record


def emit(record, stream=sys.stdout):
    stream.write(json.dumps(record, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    emit(build_outcome_record(
        tenant_id="t-companyb", plan="enterprise", invoice_id="inv-000123",
        trace_id="1-6758a1f2-3c4d5e6f7a8b9c0d1e2f3a4b", model="claude-haiku-4-5",
        status="Succeeded", latency_ms=5230, input_tokens=6012, output_tokens=781,
        attempts=1, sla_met=True, ts_ms=1765353600000))
