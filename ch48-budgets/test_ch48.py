import datetime as dt
import json
import pathlib

import boto3
import pytest
from botocore.stub import Stubber

import spend_limits as sl
import budget_setup as bs
import sqltest
from tenant_quota import TenantQuota

HERE = pathlib.Path(__file__).resolve().parent
PAYER, PROD = "999988887777", "222233334444"
TOPIC = "arn:aws:sns:us-east-1:999988887777:companyasaasprod-finops-alerts"


def test_outage_and_block_levels():
    parts, out = sl.outage_per_hour()
    assert 2_000 < out < 2_300 and len(parts) == 3
    v = {k: sl.stop_value(k)[0] for k in sl.FALSE_STOPS}
    assert v[1.5] < v[2.0] < v[3.0] < 0 < v[5.0]           # low levels lose money on false stops
    assert sl.stop_value(5.0)[1]["routing slip to a 10x model"] == 0   # people stop it before 5x is reached


def test_decisions():
    d = sl.decide()
    assert d["production account block"] == "block at 5x a normal day"
    assert d["sandbox account block"].startswith("block") and sl.sandbox_value() > 5_000
    assert d["Standard-plan tenant quota"] == "defer" and d["CompanyB tenant quota"] == "alert only"


def test_tenant_quota_defers_standard_only():
    q = TenantQuota({"t-companyd": 1_000, "t-companyb": 1_000}, {"t-companyd": "standard", "t-companyb": "enterprise"})
    now = dt.datetime(2026, 12, 10, 15, tzinfo=dt.timezone.utc)
    assert q.admit("t-companyd", 1_300, now) == ("invoke", "t-companyd: 130% of contracted daily tokens")
    assert q.admit("t-companyd", 300, now) == ("defer", None)
    assert q.admit("t-companyb", 2_000, now)[0] == "invoke"
    assert q.admit("t-companyd", 100, now + dt.timedelta(hours=10))[0] == "invoke"   # new UTC day


def test_ai_budget_and_block_stubbed():
    b = boto3.client("budgets", region_name="us-east-1")
    with Stubber(b) as s:
        s.add_response("create_budget", {}, {
            "AccountId": PAYER, "NotificationsWithSubscribers": bs._alerts(TOPIC, (100,)),
            "Budget": {"BudgetName": "companyasaasprod-ai-prod-block", "BudgetLimit": {"Amount": "2285.00", "Unit": "USD"},
                       "TimeUnit": "DAILY", "BudgetType": "COST", "Metrics": ["PublicOnDemandCost"],
                       "FilterExpression": bs._filter([PROD])}})
        s.add_response("create_budget_action", {"AccountId": PAYER, "BudgetName": "companyasaasprod-ai-prod-block",
                                                "ActionId": "a1b2c3d4-0000-1111-2222-333344445555"})
        name = bs.ai_budget(b, PAYER, "companyasaasprod-ai-prod-block", 2285, [PROD], TOPIC)   # 5 x USD 457
        aid = bs.block_bedrock(b, PAYER, name, TOPIC)
    assert aid.startswith("a1b2")


def test_principal_budget_and_status_stubbed():
    b = boto3.client("budgets", region_name="us-east-1")
    role = "arn:aws:iam::222233334444:role/companyasaasprod-agent"
    item = {"BudgetName": "companyasaasprod-ai-agent", "Spend": {"Amount": "61.20", "Unit": "USD"},
            "BudgetLimit": {"Amount": "60.00", "Unit": "USD"}, "LimitStatus": "LIMIT_REACHED"}
    with Stubber(b) as s:
        s.add_response("create_budget", {})
        s.add_response("describe_budget_spend_for_principal", {"SpendByBudget": [item], "NextToken": "n"})
        s.add_response("describe_budget_spend_for_principal", {"SpendByBudget": []})
        bs.principal_budget(b, PAYER, "companyasaasprod-ai-agent", 60, [PROD], [role], TOPIC)
        st = bs.principal_status(b, PAYER, role)
    assert st == {"companyasaasprod-ai-agent": (61.2, 60.0, "LIMIT_REACHED")}


def test_query_48_1_and_scp():
    con = sqltest.companyasaasprod_db(scale=0.002)
    rows, start = [], dt.date(2026, 9, 1)
    for i in range(60):
        cost = 450.0 * (1.8 if i % 7 == 0 else 1.0) * (6.0 if i == 59 else 1.0)
        rows.append(f"('{PROD}', TIMESTAMP '{start + dt.timedelta(days=i)} 12:00:00', 'AmazonBedrock', 'Usage', "
                    f"'USE1-NovaLite-output-tokens', {cost})")
    con.execute("CREATE TABLE c48 AS SELECT * FROM (VALUES " + ",".join(rows) + ") AS v(line_item_usage_account_id, "
                "line_item_usage_start_date, line_item_product_code, line_item_line_item_type, line_item_usage_type, "
                "pricing_public_on_demand_cost)")
    df = sqltest.run(con, HERE / "sql/48-01-daily-budget-fit.sql", cur_table="c48")
    r = df.iloc[0]
    assert r["days_scored"] == 46 and r["at_5x"] == 1 and r["at_1_5x"] > r["at_2x"] == 1
    scp = json.loads((HERE / "scp-commitment-approval.json").read_text())
    assert "savingsplans:CreateSavingsPlan" in scp["Statement"][0]["Action"] and scp["Statement"][0]["Effect"] == "Deny"
