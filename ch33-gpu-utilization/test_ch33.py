import datetime as dt
import pathlib

import boto3
import pytest
from botocore.stub import Stubber

import gpu_util as gu
import pull_gpu_metrics as pg
import sqltest

import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'ch13-cost-categories'))
import ch13_offline  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent


def test_gpu_hour_from_snapshot():
    assert gu.gpu_hour_usd() == pytest.approx(4.6016 / 4)


def test_metrics_by_hand():
    p = gu.PODS["doc-layout"]
    r = gu.metrics("doc-layout", p)
    rate = 3_000_000 / (730 * 3600) / 2
    assert r["gpu_util"] == pytest.approx(rate * 0.095)
    assert r["sm_active"] == pytest.approx(r["gpu_util"] * 20 / 58)
    assert gu.best_batch(p, p["best"]) == 32 and 2 * gu.batch_ms(p["best"], 32) <= 1500 < 2 * gu.batch_ms(p["best"], 33)


def test_full_gpu_util_hides_waste():
    r = gu.metrics("eval-batch", gu.PODS["eval-batch"])
    assert r["gpu_util"] == pytest.approx(1.0, abs=0.01) and r["slo_capacity_used"] < 0.31
    assert gu.verdict(r).startswith("busy but inefficient")


def test_ranking_flips_between_metrics():
    rows = {r["pod"]: r for r in gu.main(["--json"])}
    by_util = sorted(rows, key=lambda k: -rows[k]["gpu_util"])
    assert by_util[0] == "eval-batch"
    assert all(rows[k]["usd_per_1k"] > 9 * rows[k]["floor_usd_per_1k"] for k in rows)
    assert gu.verdict(rows["doc-layout"]).startswith("idle") and gu.verdict(rows["reranker"]).startswith("idle")
    assert gu.verdict({"gpu_util": 0.9, "sm_active": 0.8, "slo_capacity_used": 0.85}).startswith("above band")


def test_pull_gpu_metrics_stubbed():
    cw = boto3.client("cloudwatch", region_name="us-east-1")
    end = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
    with Stubber(cw) as st:
        st.add_response("get_metric_data", {"MetricDataResults": [
            {"Id": "m0", "Label": "pod_gpu_utilization", "Values": [98.0, 96.0], "StatusCode": "Complete"},
            {"Id": "m1", "Label": "pod_gpu_tensor_core_utilization", "Values": [2.0, 1.0], "StatusCode": "Complete"}]},
            {"MetricDataQueries": pg.queries("c", "eval", "eval-batch", "eval-batch"),
             "StartTime": end - dt.timedelta(hours=24), "EndTime": end})
        r = pg.pull(cw, "c", "eval", "eval-batch", "eval-batch", end=end)
    assert r["gpu_util_pct"] == 97.0 and r["tensor_per_busy"] == pytest.approx(1.5 / 97)


def test_query_33_1_cost_per_unit():
    con = ch13_offline.build(scale=0.01)
    con.execute("""CREATE TABLE units AS SELECT * FROM (VALUES ('2026-11', 'ingest', 'page', 6000),
                   ('2026-11', 'assistant', 'question', 360), ('2026-10', 'ingest', 'page', 1))
                   AS v(billing_period, namespace, unit, units)""")
    df = sqltest.run(con, HERE / "sql/33-01-gpu-cost-per-unit.sql", units_table="units")
    assert set(df.namespace) == {"ingest", "assistant"}
    row = df[df.namespace == "ingest"].iloc[0]
    assert row.usd_per_1k_units == pytest.approx(1000 * row.gpu_node_cost_usd / 6000, rel=1e-3)
    assert (df.usd_per_1k_units >= df.usd_per_1k_units_excl_idle).all()
