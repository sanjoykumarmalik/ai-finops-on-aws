import boto3
import pytest
from botocore.stub import Stubber

import playbook as pb
import readiness as rd


def test_dependencies_are_valid_and_acyclic():
    for k, it in pb.ITEMS.items():
        assert all(d in pb.ITEMS for d in it[5])
    plan = pb.schedule()
    for k, (s, e) in plan.items():
        assert all(plan[d][1] <= s for d in pb.ITEMS[k][5])
    assert len(plan) == len(pb.ITEMS)


def test_density_beats_chapter_order():
    r_ch, rr_ch = pb.savings(pb.schedule(order="chapter"))
    r_d, rr_d = pb.savings(pb.schedule())
    assert r_d > 1.4 * r_ch and rr_d > 2 * rr_ch


def test_chargeback_lane_lands_by_day_90():
    assert pb.schedule()["pricing"][1] > pb.WEEKS
    lane = pb.schedule(first=pb.CHARGEBACK_LANE)
    assert lane["pricing"][1] <= pb.WEEKS
    assert pb.savings(lane)[0] > 0.85 * pb.savings(pb.schedule())[0]


def test_day_30_foundations():
    ph = pb.phases(pb.schedule(first=pb.CHARGEBACK_LANE))
    assert {"cur", "logging", "outcomes", "protect", "tags", "baseline"} <= set(ph[30])


def test_aws_signals_stubbed():
    ex = boto3.client("bcm-data-exports", region_name="us-east-1")
    ce = boto3.client("ce", region_name="us-east-1")
    br = boto3.client("bedrock", region_name="us-east-1")
    bu = boto3.client("budgets", region_name="us-east-1")
    with Stubber(ex) as se, Stubber(ce) as sc, Stubber(br) as sb, Stubber(bu) as su:
        se.add_response("list_exports", {"Exports": [{"ExportArn": "arn:aws:bcm-data-exports:us-east-1:999988887777:export/ai-cur2",
                                                       "ExportName": "ai-cur2", "ExportStatus": {"StatusCode": "HEALTHY"}}]})
        sc.add_response("list_cost_allocation_tags", {"CostAllocationTags": [
            {"TagKey": t, "Type": "UserDefined", "Status": "Active"} for t in ("tenant", "feature", "plan")]})
        sb.add_response("get_model_invocation_logging_configuration",
                        {"loggingConfig": {"s3Config": {"bucketName": "companyasaasprod-invocation-logs"}}})
        sc.add_response("get_anomaly_monitors", {"AnomalyMonitors": [{"MonitorName": "companyasaasprod-ai-services",
                                                                     "MonitorType": "DIMENSIONAL"}]})
        su.add_response("describe_budgets", {"Budgets": []})
        sig = rd.aws_signals(ex, ce, br, bu, "999988887777")
    assert sig == {"cur_export_healthy": True, "tags_active": True, "invocation_logging": True,
                   "anomaly_monitor": True, "ai_budget": False}


def test_evaluate_exit_criteria():
    s = {"cur_export_healthy": True, "tags_active": True, "invocation_logging": True, "anomaly_monitor": True,
         "ai_budget": True, "baseline_features": 3, "unattributed_share": 0.004, "tag_coverage": 0.97,
         "digests_sent": 2, "statement_diff_usd": 0.03, "tenants": 4, "tenants_with_margin": 4, "decisions_logged": 7}
    out, reached = rd.evaluate(s)
    assert reached == 60 and ("tenant statements reconcile to the cent", False) in out[90]
    s["statement_diff_usd"] = 0.004
    assert rd.evaluate(s)[1] == 90
    s["ai_budget"] = False
    assert rd.evaluate(s)[1] == 0
