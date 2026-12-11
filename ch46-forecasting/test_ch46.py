import datetime as dt
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import cost_forecast as cf
import forecasting as fc
import sqltest

HERE = pathlib.Path(__file__).resolve().parent


def test_history_has_the_book_decisions():
    h = fc.history()
    assert len(h) == fc.MONTHS + 3
    assert h[23]["unit"]["assistant"] == pytest.approx(fc.BASE_UNIT["assistant"] * 0.66 * 0.45)
    assert h[8]["invoices"] > h[7]["invoices"] + 200_000                  # CompanyC onboarding step


def test_drivers_beat_series_and_blind_drivers():
    b = {m: fc.backtest(m) for m in ("trend", "invoices", "drivers_blind", "drivers")}
    assert b["drivers"]["mape"] < 0.5 * b["trend"]["mape"]
    assert b["drivers_blind"]["mape"] > 0.9 * b["trend"]["mape"]          # drivers without the decision log
    assert abs(b["drivers"]["bias"]) < 0.02 and b["drivers"]["n"] == 48


def test_forecast_respects_scheduled_steps():
    h = fc.history()
    f = fc.forecast(h, 23, "drivers")
    assert f[2] > f[1] * 1.05                                             # Feb 2027 onboarding is in the forecast
    assert fc.forecast(h, 19, "drivers")[0] < fc.forecast(h, 19, "drivers_blind")[0]   # Ch 40 decision at m20


def test_forecast_window_starts_today():
    assert cf.forecast_window(dt.date(2026, 12, 10)) == ("2026-12-10", "2027-04-01")


def test_ce_forecast_stubbed():
    ce = boto3.client("ce", region_name="us-east-1")
    s3 = boto3.client("s3", region_name="us-east-1")
    resp = {"Total": {"Amount": "70000", "Unit": "USD"}, "ForecastResultsByTime": [
        {"TimePeriod": {"Start": f"2027-0{i}-01", "End": f"2027-0{i + 1}-01"}, "MeanValue": "23000",
         "PredictionIntervalLowerBound": "21000", "PredictionIntervalUpperBound": "25000"} for i in (1, 2, 3)]}
    with Stubber(ce) as sc, Stubber(s3) as ss:
        sc.add_response("get_cost_forecast", resp, {"TimePeriod": {"Start": "2027-01-01", "End": "2027-04-01"},
                                                    "Metric": "UNBLENDED_COST", "Granularity": "MONTHLY",
                                                    "PredictionIntervalLevel": 80,
                                                    "Filter": {"Tags": {"Key": "feature", "Values": ["agent"],
                                                                        "MatchOptions": ["EQUALS"]}}})
        ss.add_response("put_object", {}, {"Bucket": "b", "Key": "forecasts/made_on=2026-12-10/forecasts.csv",
                                           "Body": ANY, "ServerSideEncryption": "aws:kms"})
        f = cf.ce_forecast(ce, "2027-01-01", "2027-04-01", feature_tag="agent")
        cf.record(s3, "b", "2026-12-10", cf.rows("2026-12-10", "ce", "agent", f))
    assert [x["target_month"] for x in f] == ["2027-01", "2027-02", "2027-03"] and f[0]["low"] == 21000


def test_query_46_1_scores_methods():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""CREATE TABLE c46 AS SELECT * FROM (VALUES
      ('2026-10','222233334444','Usage',20000.0),('2026-11','222233334444','Usage',22000.0),
      ('2026-11','999999999999','Usage',5000.0)) AS v(billing_period, line_item_usage_account_id,
      line_item_line_item_type, line_item_unblended_cost)""")
    con.execute("""CREATE TABLE f46 AS SELECT * FROM (VALUES
      ('2026-09-10','drivers','ai','2026-10',21000.0,21000.0,21000.0),
      ('2026-09-10','drivers','ai','2026-11',22000.0,22000.0,22000.0),
      ('2026-09-10','ce','ai','2026-10',18000.0,16000.0,19000.0),
      ('2026-09-10','ce','ai','2026-11',26400.0,24000.0,29000.0))
      AS v(made_on, method, scope, target_month, forecast, low, high)""")
    df = sqltest.run(con, HERE / "sql/46-01-forecast-error.sql", cur_table="c46", forecasts_table="f46",
                     ai_account="222233334444")
    d = {(r.method, r.horizon): r for r in df.itertuples()}
    assert d[("drivers", 1)].mape == pytest.approx(0.05) and d[("drivers", 2)].mape == pytest.approx(0.0)
    assert d[("ce", 1)].mape == pytest.approx(0.1) and d[("ce", 2)].mape == pytest.approx(0.2)
    assert d[("ce", 1)].interval_coverage == 0 and d[("drivers", 2)].interval_coverage == 1
