import datetime as dt
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import showback as sb
import digest
import sqltest

HERE = pathlib.Path(__file__).resolve().parent
TOPIC = "arn:aws:sns:us-east-1:111122223333:companyasaasprod-feature-owners"


def test_masking_on_budget_but_unit_cost_up():
    m = sb.masking()
    assert m["on budget"] and m["spend change"] == pytest.approx(0.054, abs=0.002)
    assert m["unit change"]["assistant"] == pytest.approx(0.40)


def test_formula_49_1_weekly_digest_wins():
    v = {o: sb.value(o)["net"] for o in sb.OPTIONS}
    assert sb.decide()["engineering"] == "weekly exception digest"
    assert v["weekly exception digest"] > v["monthly review meeting"] > v["daily dashboard"] > 0
    assert sb.lag("weekly exception digest") == 6.5


def test_quick_suite_cost():
    q = sb.quick_suite(19, 2, 1)
    assert q["total"] == pytest.approx(19 * 3 + 2 * 40 + 0.38 + 250)
    assert sb.quick_suite(19, 2, 1, infra_already_paid=True)["account fee"] == 0


def test_query_49_1_flags_only_the_regression():
    con = sqltest.companyasaasprod_db(scale=0.002)
    led, out = [], []
    start = dt.date(2026, 9, 7)                                     # a Monday
    for w in range(6):
        for f, cost, n, kind in (("extraction", 140.0, 7000, "invoice_posted"),
                                 ("assistant", 9.0, 900, "question_answered")):
            c = cost * (1.4 if (f == "assistant" and w == 5) else 1.0)
            day = start + dt.timedelta(days=7 * w + 2)
            led.append(f"('{f}', TIMESTAMP '{day} 09:00:00', {c})")
            out.append(f"('{kind}', 'Succeeded', DATE '{day}', {n})")
    con.execute("CREATE TABLE l49 AS SELECT * FROM (VALUES " + ",".join(led) + ") v(feature, cell_time, ledger_cost)")
    con.execute("CREATE TABLE o49 AS SELECT v.outcome_type, v.status, v.event_date FROM (VALUES " + ",".join(out)
                + ") v(outcome_type, status, event_date, n), range(v.n)")
    df = sqltest.run(con, HERE / "sql/49-01-weekly-cpso-exceptions.sql", ledger_table="l49", outcomes_table="o49",
                     threshold="0.1", min_cost="5")
    assert list(df["feature"]) == ["assistant"] and df.iloc[0]["change"] == pytest.approx(0.4)


def test_digest_format_and_publish():
    rows = [["assistant", "2026-10-12", "12.60", "900", "14.0000", "10.0000", "0.4"]]
    ath = boto3.client("athena", region_name="us-east-1")
    with Stubber(ath) as s:
        s.add_response("start_query_execution", {"QueryExecutionId": "q1"})
        s.add_response("get_query_execution", {"QueryExecution": {"Status": {"State": "SUCCEEDED"}}})
        s.add_response("get_query_results", {"ResultSet": {"Rows": [
            {"Data": [{"VarCharValue": c} for c in digest.QUERY_COLUMNS]},
            {"Data": [{"VarCharValue": c} for c in rows[0]]}]}})
        text = digest.weekly_digest(ath, "SELECT 1", "finops", "2026-10-12", sleep=lambda s: None)
    assert "assistant: USD 14.00 per 1K successful outcomes, +40%" in text
    assert "no feature moved" in digest.format_digest([], "2026-10-19")
    sns = boto3.client("sns", region_name="us-east-1")
    with Stubber(sns) as s:
        s.add_response("publish", {"MessageId": "m-1"}, {"TopicArn": TOPIC, "Subject": ANY, "Message": text})
        assert digest.publish(sns, TOPIC, "2026-10-12", text) == "m-1"


def test_monthly_dataset_stubbed():
    qs = boto3.client("quicksight", region_name="us-east-1")
    ds = "arn:aws:quicksight:us-east-1:111122223333:datasource/companyasaasprod-athena"
    with Stubber(qs) as s:
        s.add_response("create_data_set", {"Status": 201, "DataSetId": "companyasaasprod-tenant-statement"})
        s.add_response("create_refresh_schedule", {"Status": 200, "ScheduleId": "monthly-after-close"}, {
            "AwsAccountId": "111122223333", "DataSetId": "companyasaasprod-tenant-statement", "Schedule": {
                "ScheduleId": "monthly-after-close", "RefreshType": "FULL_REFRESH",
                "ScheduleFrequency": {"Interval": "MONTHLY", "RefreshOnDay": {"DayOfMonth": "6"},
                                      "TimeOfTheDay": "06:00", "Timezone": "America/New_York"}}})
        assert digest.monthly_dataset(qs, "111122223333", ds, "SELECT * FROM tenant_statement") == "monthly-after-close"
