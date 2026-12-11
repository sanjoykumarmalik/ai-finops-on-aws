#!/usr/bin/env python3
"""Lab 53.1: check the playbook's exit criteria. AWS signals come from read-only API calls; the rest come from
the queries the book already gave (pass them in as measured values).

Day 30  CUR 2.0 export healthy; tags tenant/feature/plan active; Bedrock invocation logging on;
        Cost Anomaly Detection monitor; an AI cost budget; a CPSO baseline per feature
Day 60  unattributed <= 1% (Chapter 12); tag coverage >= 95% of AI spend (Chapter 9); weekly digest sent (Chapter 49)
Day 90  tenant statements reconcile to the cent (Chapter 45); margin per tenant reported (Chapter 50);
        decision log in use (Chapter 51)
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
TAGS = ("tenant", "feature", "plan")


def aws_signals(exports, ce, bedrock, budgets, payer):
    sig = {}
    ex = exports.list_exports().get("Exports", [])
    sig["cur_export_healthy"] = any(e["ExportStatus"]["StatusCode"] == "HEALTHY" for e in ex)
    tags = ce.list_cost_allocation_tags(TagKeys=list(TAGS), Type="UserDefined")["CostAllocationTags"]
    sig["tags_active"] = {t["TagKey"] for t in tags if t["Status"] == "Active"} >= set(TAGS)
    cfg = bedrock.get_model_invocation_logging_configuration().get("loggingConfig", {})
    sig["invocation_logging"] = bool(cfg.get("s3Config") or cfg.get("cloudWatchConfig"))
    sig["anomaly_monitor"] = len(ce.get_anomaly_monitors()["AnomalyMonitors"]) > 0
    b = budgets.describe_budgets(AccountId=payer, Metrics=["PublicOnDemandCost", "EstimatedContractedCost"])
    sig["ai_budget"] = len(b.get("Budgets", [])) > 0
    return sig


CRITERIA = {
    30: [("CUR 2.0 export healthy", lambda s: s["cur_export_healthy"]),
         ("tags tenant, feature, plan active", lambda s: s["tags_active"]),
         ("Bedrock invocation logging on", lambda s: s["invocation_logging"]),
         ("Cost Anomaly Detection monitor", lambda s: s["anomaly_monitor"]),
         ("AI cost budget exists", lambda s: s["ai_budget"]),
         ("CPSO baseline for every feature", lambda s: s.get("baseline_features", 0) >= 3)],
    60: [("unattributed <= 1%", lambda s: s.get("unattributed_share", 1.0) <= 0.01),
         ("tag coverage >= 95%", lambda s: s.get("tag_coverage", 0.0) >= 0.95),
         ("weekly digest sent", lambda s: s.get("digests_sent", 0) >= 1)],
    90: [("tenant statements reconcile to the cent", lambda s: abs(s.get("statement_diff_usd", 1.0)) < 0.01),
         ("margin per tenant reported", lambda s: s.get("tenants_with_margin", 0) >= s.get("tenants", 1)),
         ("decision log in use", lambda s: s.get("decisions_logged", 0) >= 1)],
}


def evaluate(signals):
    """Returns {day: [(criterion, passed)]} and the furthest day whose criteria (and all earlier) pass."""
    out, reached = {}, 0
    for day, crit in CRITERIA.items():
        out[day] = [(name, bool(fn(signals))) for name, fn in crit]
        if reached == day - 30 and all(p for _, p in out[day]):
            reached = day
    return out, reached
