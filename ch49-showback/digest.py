#!/usr/bin/env python3
"""Lab 49.1: the weekly exception digest for feature owners, and the monthly Quick Sight dataset for finance.

weekly_digest()   runs Query 49.1 in Athena (Chapter 45's athena_rows) and formats only the exceptions
publish()         sends the digest to the feature owners' SNS topic (an email subscription per owner)
monthly_dataset() a SPICE dataset over the tenant statement (Query 45.1's output table) with a refresh on the
                  6th of each month, after the invoice closes
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "ch45-tenant-attribution"))
from statement import athena_rows  # noqa: E402


def weekly_digest(athena, sql, workgroup, week, sleep=None):
    rows = athena_rows(athena, sql, workgroup, **({"sleep": sleep} if sleep else {}))
    return format_digest([dict(zip(QUERY_COLUMNS, r)) for r in rows], week)


QUERY_COLUMNS = ("feature", "week", "cost_usd", "successes", "cpso_per_1k", "prior_cpso_per_1k", "change")


def format_digest(rows, week):
    if not rows:
        return f"CompanyASaaSProd AI unit costs, week of {week}: no feature moved by 10% or more. Nothing to do."
    lines = [f"CompanyASaaSProd AI unit costs, week of {week}: {len(rows)} exception(s)", ""]
    for r in rows:
        lines.append(f"- {r['feature']}: USD {float(r['cpso_per_1k']):.2f} per 1K successful outcomes, "
                     f"{float(r['change']):+.0%} vs the 4 weeks before (USD {float(r['prior_cpso_per_1k']):.2f}); "
                     f"weekly cost USD {float(r['cost_usd']):,.0f}")
    lines += ["", "Owner: reply with the cause (decision log entry, regression, or volume mix) by Friday."]
    return "\n".join(lines)


def publish(sns, topic_arn, week, text):
    return sns.publish(TopicArn=topic_arn, Subject=f"AI unit-cost exceptions, week of {week}"[:100],
                       Message=text)["MessageId"]


COLUMNS = [("tenant_id", "STRING"), ("line", "STRING"), ("cost", "DECIMAL"), ("period", "STRING")]


def monthly_dataset(qs, account, datasource_arn, sql, dataset_id="companyasaasprod-tenant-statement"):
    qs.create_data_set(
        AwsAccountId=account, DataSetId=dataset_id, Name="CompanyASaaSProd tenant statement", ImportMode="SPICE",
        PhysicalTableMap={"statement": {"CustomSql": {
            "DataSourceArn": datasource_arn, "Name": "tenant_statement", "SqlQuery": sql,
            "Columns": [{"Name": n, "Type": t} for n, t in COLUMNS]}}})
    r = qs.create_refresh_schedule(AwsAccountId=account, DataSetId=dataset_id, Schedule={
        "ScheduleId": "monthly-after-close", "RefreshType": "FULL_REFRESH",
        "ScheduleFrequency": {"Interval": "MONTHLY", "RefreshOnDay": {"DayOfMonth": "6"},
                              "TimeOfTheDay": "06:00", "Timezone": "America/New_York"}})
    return r["ScheduleId"]
