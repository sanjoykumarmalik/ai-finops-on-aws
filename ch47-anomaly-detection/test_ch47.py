import datetime as dt
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import anomaly_economics as ae
import anomaly_setup as su
import sqltest

HERE = pathlib.Path(__file__).resolve().parent
TOPIC = "arn:aws:sns:us-east-1:111122223333:companyasaasprod-finops-alerts"


def test_loss_formula_and_budget_latency():
    assert ae.loss(100, 10, 24) == 1000 and ae.loss(100, 48, 1.5) == pytest.approx(200)
    assert ae.latency("AI cost budget", 2400) < 0.3 and ae.latency("AI cost budget", 55) > 4


def test_hour_and_day_classes():
    d = ae.decide()
    assert d["leaked key: top model at quota"] == "within 1 hour"
    assert d["extraction retry storm"] == "within 1 hour" and d["routing slip to a 10x model"] == "within 1 hour"
    assert d["agent loop storm (capped $0.85/task)"] == "next day"           # Chapter 42's budget did this
    assert d["one tenant's volume doubles"] == "next day"


def test_method_portfolio():
    cad = ae.annual(("Cost Anomaly Detection",))
    full = ae.annual(tuple(ae.LATENCY_H))
    assert cad > 20 * full
    assert ae.annual(("token alarm", "Cost Anomaly Detection", "ledger (daily)")) < \
        ae.annual(("AI cost budget", "Cost Anomaly Detection", "ledger (daily)"))
    assert ae.alarm_cost()["token alarm"] == pytest.approx(6 * 2 * 3 * 0.10)


def test_token_alarm_stubbed():
    cw = boto3.client("cloudwatch", region_name="us-east-1")
    with Stubber(cw) as s:
        s.add_response("put_metric_alarm", {}, {
            "AlarmName": "bedrock-OutputTokenCount-us.anthropic.claude-haiku-4-5-20251001-v1-0-anomaly",
            "AlarmDescription": ANY, "ActionsEnabled": True, "AlarmActions": [TOPIC],
            "ComparisonOperator": "GreaterThanUpperThreshold", "EvaluationPeriods": 3, "DatapointsToAlarm": 3,
            "ThresholdMetricId": "band", "TreatMissingData": "notBreaching", "Metrics": ANY, "Tags": ANY})
        n = su.token_alarm(cw, "us.anthropic.claude-haiku-4-5-20251001-v1:0", TOPIC)
    assert n.endswith("-anomaly")


def test_cad_stubbed():
    ce = boto3.client("ce", region_name="us-east-1")
    mon = "arn:aws:ce::111122223333:anomalymonitor/abcd-1234"
    with Stubber(ce) as s:
        s.add_response("create_anomaly_monitor", {"MonitorArn": mon},
                       {"AnomalyMonitor": {"MonitorName": "companyasaasprod-ai-services", "MonitorType": "DIMENSIONAL",
                                           "MonitorDimension": "SERVICE"}})
        s.add_response("create_anomaly_subscription", {"SubscriptionArn": "arn:aws:ce::111122223333:anomalysubscription/x"},
                       {"AnomalySubscription": ANY})
        m, sub = su.cad_monitor(ce, TOPIC)
    assert m == mon and sub.endswith("/x")


def test_query_47_1_flags_spike():
    con = sqltest.companyasaasprod_db(scale=0.002)
    start = dt.date(2026, 10, 1)
    rows = []
    for i in range(42):
        day = start + dt.timedelta(days=i)
        for t, c in (("t-companyb", 280.0), ("t-companyd", 22.0)):
            cost = c * (2.2 if (t == "t-companyd" and i == 41) else 1.0)
            rows.append(f"('{t}', TIMESTAMP '{day} 10:00:00', {cost})")
    rows.append(f"('unattributed', TIMESTAMP '{start + dt.timedelta(days=41)} 10:00:00', 500.0)")
    con.execute("CREATE TABLE l47 AS SELECT * FROM (VALUES " + ",".join(rows) + ") AS v(tenant_id, cell_time, ledger_cost)")
    df = sqltest.run(con, HERE / "sql/47-01-tenant-daily-anomalies.sql", ledger_table="l47", ratio="1.5", min_excess="20")
    assert list(df["tenant_id"]) == ["t-companyd"] and df.iloc[0]["ratio"] == pytest.approx(2.2)
