#!/usr/bin/env python3
"""Lab 46.1: record Cost Explorer's forecast next to the driver forecast, every month, for Query 46.1.

Cost Explorer's GetCostForecast models the spend series itself, with a prediction interval. The driver
forecast (Formula 46.1) comes from forecasting.py fed with your own volumes, decision log and pipeline.
Both are written to the same forecasts table, so Query 46.1 can score them against actuals as months close.
Each GetCostForecast call costs USD 0.01 (Cost Explorer API pricing).
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import csv
import datetime as dt
import io


def ce_forecast(ce, start, end, feature_tag=None, level=80):
    kw = {"TimePeriod": {"Start": start, "End": end}, "Metric": "UNBLENDED_COST", "Granularity": "MONTHLY",
          "PredictionIntervalLevel": level}
    if feature_tag:
        kw["Filter"] = {"Tags": {"Key": "feature", "Values": [feature_tag], "MatchOptions": ["EQUALS"]}}
    r = ce.get_cost_forecast(**kw)
    return [{"target_month": x["TimePeriod"]["Start"][:7], "forecast": float(x["MeanValue"]),
             "low": float(x["PredictionIntervalLowerBound"]), "high": float(x["PredictionIntervalUpperBound"])}
            for x in r["ForecastResultsByTime"]]


def rows(made_on, method, scope, forecasts):
    return [[made_on, method, scope, f["target_month"], round(f["forecast"], 2), round(f.get("low", f["forecast"]), 2),
             round(f.get("high", f["forecast"]), 2)] for f in forecasts]


def to_csv(all_rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["made_on", "method", "scope", "target_month", "forecast", "low", "high"])
    w.writerows(all_rows)
    return buf.getvalue()


def record(s3, bucket, made_on, all_rows):
    key = f"forecasts/made_on={made_on}/forecasts.csv"
    s3.put_object(Bucket=bucket, Key=key, Body=to_csv(all_rows).encode(), ServerSideEncryption="aws:kms")
    return key


def forecast_window(today, n=3):
    """GetCostForecast needs a start no later than today: forecast from today to the end of the n-th next month.
    The first result is the rest of the current month; the next n results are whole months."""
    first = dt.date(today.year, today.month, 1)
    for _ in range(n + 1):
        first = (first + dt.timedelta(days=32)).replace(day=1)
    return today.isoformat(), first.isoformat()
