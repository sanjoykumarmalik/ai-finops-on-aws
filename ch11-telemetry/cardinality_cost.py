#!/usr/bin/env python3
"""What does a metric dimension cost? Classic CloudWatch custom metrics versus
logs (EMF properties) versus OpenTelemetry metrics, for CompanyASaaSProd's volume.

Chapter 11, Section 11.4 and worked example.

Pricing rules used, all from the AWS Price List (AmazonCloudWatch offer
20261208053522, us-east-1) and the CloudWatch pricing page, 2026-12-10:
  - Each unique combination of metric name and dimension values is one custom
    metric, billed per metric-month in tiers (CW:MetricMonitorUsage:
    0.30 first 10k, 0.10 next 240k, 0.05 next 750k, 0.02 above 1M).
  - Custom metric charges are prorated by the hour: a series that receives data
    in h hours of a 730-hour month costs h/730 metric-months.
  - EMF records are CloudWatch Logs ingestion (USE1-DataProcessing-Bytes,
    0.50 per GB, Standard class) plus storage (0.03 per GB-month).
  - OTel metrics are billed per GB ingested (CW:OTEL:Bytes, 0.50 per GB), with
    no per-series charge.
Volumes and record sizes are [ILLUSTRATIVE]; prices are [MEASURED].
Status: [TESTED-OFFLINE].
"""
import json
import pathlib

HOURS_PER_MONTH = 730
SNAP = pathlib.Path(__file__).resolve().parent.parent / "common/pricing/observability-us-east-1-2026-12-10.json"


def _rows(usagetype):
    rows = [r for r in json.loads(SNAP.read_text())["rows"] if r["usagetype"] == usagetype]
    if not rows:
        raise KeyError(usagetype)
    return sorted(rows, key=lambda r: float(r["begin_range"]))


def metric_month_cost(metric_months):
    """Tiered custom-metric cost for a total number of metric-months."""
    cost, left = 0.0, metric_months
    for r in _rows("CW:MetricMonitorUsage"):
        lo = float(r["begin_range"])
        hi = float("inf") if r["end_range"] == "Inf" else float(r["end_range"])
        take = max(0.0, min(left, hi - lo))
        cost += take * r["usd_per_unit"]
        left -= take
        if left <= 0:
            break
    return cost


def classic_design(series, metrics_per_series):
    """series: list of (count, active_hours_per_month). Returns (metric_months, usd)."""
    mm = sum(n * metrics_per_series * min(h, HOURS_PER_MONTH) / HOURS_PER_MONTH for n, h in series)
    return mm, metric_month_cost(mm)


def bytes_cost(records, bytes_per_record, usagetype, retention_months=0):
    gb = records * bytes_per_record / 1e9
    cost = gb * _rows(usagetype)[0]["usd_per_unit"]
    if retention_months:
        cost += gb * retention_months * _rows("USE1-TimedStorage-ByteHrs")[0]["usd_per_unit"]
    return gb, cost


# CompanyASaaSProd, one month [ILLUSTRATIVE]
CALLS_PER_MONTH = 1_520_000       # extraction attempts 1.25M + assistant 180k + agent steps ~90k
METRICS_PER_SERIES = 7            # Calls, InputTokens, OutputTokens, CacheRead, CacheWrite, LatencyMs, Errors
EMF_BYTES = 800                   # one EMF record from genai_telemetry.py (~765 bytes measured with a request ID)
OTEL_POINT_BYTES = 180            # one OTLP data point with 4 labels, assumed


def companyasaasprod_designs():
    designs = {
        # (Feature, Plan, Model): 9 live combinations, every hour
        "A  Feature x Plan x Model": [(9, 730)],
        # + TenantId: 3 named tenants x ~3 combos all month; 412 long-tail tenants
        #   x ~2 combos, active ~250 h/month
        "B  + TenantId": [(9, 730), (412 * 2, 250)],
        # + TraceId: one series per model call, active 1 hour each
        "C  + TraceId": [(CALLS_PER_MONTH, 1)],
    }
    out = []
    for name, series in designs.items():
        mm, usd = classic_design(series, METRICS_PER_SERIES)
        out.append((name, mm, usd))
    gb, emf_usd = bytes_cost(CALLS_PER_MONTH, EMF_BYTES, "USE1-DataProcessing-Bytes", retention_months=3)
    # OTel: delta temporality, 60 s export, one point per active series per minute per metric
    otel_points = (9 + 412 * 2 * 250 / 730) * METRICS_PER_SERIES * 60 * HOURS_PER_MONTH
    ogb, otel_usd = bytes_cost(otel_points, OTEL_POINT_BYTES, "CW:OTEL:Bytes")
    return out, (gb, emf_usd), (ogb, otel_usd)


def main():
    designs, (gb, emf_usd), (ogb, otel_usd) = companyasaasprod_designs()
    print("CompanyASaaSProd GenAI telemetry, one month, us-east-1, prices 2026-12-10 [ILLUSTRATIVE volumes]")
    print(f"{'Classic custom-metric design':34s}{'metric-months':>15s}{'USD/month':>12s}")
    for name, mm, usd in designs:
        print(f"{name:34s}{mm:15,.0f}{usd:12,.2f}")
    print(f"{'EMF records (logs), 3-month retention':40s}{gb:9,.2f} GB{emf_usd:12,.2f}")
    print(f"{'OTel metrics with TenantId label':40s}{ogb:9,.2f} GB{otel_usd:12,.2f}")


if __name__ == "__main__":
    main()
