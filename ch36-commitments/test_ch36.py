import pathlib

import boto3
import pytest
from botocore.stub import Stubber

import commitments as cm
import sp_recommendation as spr
import sqltest
from tiered_prices import BATCH5, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH5)


def test_rates_from_snapshot():
    assert T.savings_plan(cm.CSP, "1 year No Upfront Compute Savings Plan", "BoxUsage:g6.2xlarge") == pytest.approx(0.79552)
    assert T.savings_plan(cm.CSP, "1 year No Upfront g6 EC2 Instance Savings Plan in us-east-1", "BoxUsage:g6.2xlarge") == pytest.approx(0.63642)
    assert cm.sagemaker_option(T)["discount"] == pytest.approx(1 - 0.154788 / 0.214)


def test_formula_36_1():
    hourly = [1.0] * 60 + [2.0] * 40
    assert cm.commit_level(hourly, 0.186) == 1.0        # 2.0 is reached in 40% < 81.4% of hours
    assert cm.commit_level(hourly, 0.65) == 2.0         # 40% >= 35%
    flat = cm.evaluate([1.0] * 10, 1.0, 0.8, 1.0)
    assert flat["monthly"] == pytest.approx(8.0) and flat["utilization"] == 1.0


def test_options_cover_the_always_on_node():
    hourly, rows = cm.options(T)
    assert sum(hourly) == pytest.approx(1041, abs=2)
    for k in ("Compute SP 1y no upfront", "Compute SP 3y no upfront", "g6 Instance SP 1y no upfront"):
        assert rows[k]["level_od"] == pytest.approx(0.9776) and rows[k]["utilization"] == pytest.approx(1.0)
    assert rows["g6 Instance SP 3y no upfront"]["level_od"] > 0.9776     # 54% off: worth covering part-time hours


def test_lock_in_flips_the_ranking():
    _, rows = cm.options(T)
    stay = {k: cm.stranded(rows, k, 99) for k in rows if k != "on-demand only"}
    moved = {k: cm.stranded(rows, k, 12) for k in rows if k != "on-demand only"}
    assert max(stay, key=stay.get) == "g6 Instance SP 3y no upfront"
    assert max(moved, key=moved.get) == "Compute SP 3y no upfront" and moved["g6 Instance SP 3y no upfront"] < 0


def test_commit_before_right_sizing_costs_more_than_on_demand():
    pre = cm.committed_before_right_sizing(T)
    assert pre["extra_vs_on_demand"] > 1000 and pre["utilization"] < 0.35


def test_recommendation_stubbed():
    ce = boto3.client("ce", region_name="us-east-1")
    with Stubber(ce) as st:
        st.add_response("get_savings_plans_purchase_recommendation", {"SavingsPlansPurchaseRecommendation": {
            "SavingsPlansPurchaseRecommendationSummary": {"HourlyCommitmentToPurchase": "0.561",
                                                          "EstimatedMonthlySavingsAmount": "304.2",
                                                          "EstimatedSavingsPercentage": "29.2"}}},
                        {"SavingsPlansType": "COMPUTE_SP", "TermInYears": "THREE_YEARS", "PaymentOption": "NO_UPFRONT",
                         "LookbackPeriodInDays": "THIRTY_DAYS"})
        r = spr.recommend(ce, "compute")
    assert r["hourly_commitment"] == pytest.approx(0.561) and r["estimated_monthly_savings"] == pytest.approx(304.2)


def test_query_36_1():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""CREATE TABLE sp AS SELECT * FROM (VALUES
      ('2026-11','AmazonEC2','SavingsPlanCoveredUsage','BoxUsage:g6.2xlarge', 713.6, NULL, NULL, NULL),
      ('2026-11','AmazonEC2','Usage','BoxUsage:g6.2xlarge', 327.4, NULL, NULL, NULL),
      ('2026-11','AmazonSageMaker','Usage','USE1-AsyncInf:ml.c7i.xlarge', 156.2, NULL, NULL, NULL),
      ('2026-11','ComputeSavingsPlans','SavingsPlanRecurringFee','ComputeSP:3yrNoUpfront', 0, 'arn:sp/1', 409.5, 409.5))
      AS v(billing_period, line_item_product_code, line_item_line_item_type, line_item_usage_type,
           pricing_public_on_demand_cost, savings_plan_savings_plan_a_r_n, savings_plan_total_commitment_to_date,
           savings_plan_used_commitment)""")
    df = sqltest.run(con, HERE / "sql/36-01-savings-plan-utilization-coverage.sql", cur_table="sp").set_index(["measure", "subject"])
    assert df.loc[("coverage", "ec2-g6"), "ratio"] == pytest.approx(713.6 / 1041, abs=1e-4)
    assert df.loc[("coverage", "sagemaker"), "ratio"] == 0
    assert df.loc[("utilization", "arn:sp/1"), "ratio"] == 1.0
