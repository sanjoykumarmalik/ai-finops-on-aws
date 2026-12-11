#!/usr/bin/env python3
"""The cost anomaly runbook: detect, triage, contain, attribute, fix, learn (Chapter 55).

Formula 55.1 (severity from the projected 24-hour loss, using Chapter 47's and 48's thresholds):
  projected loss = excess USD per hour x 24
  SEV1  projected loss >= USD 2,285 (Chapter 48's production block level, 5 x a normal day): page now,
        contain within 30 minutes, incident commander
  SEV2  projected loss >= USD 500 (Chapter 47's hour-class threshold): page now, contain within 4 hours
  SEV3  otherwise: next business day, through the weekly digest owner (Chapter 49)
triage() matches the dimension that moved (from Query 55.1 or the invocation logs) to a known anomaly type and
returns its playbook: who owns it, how to contain it, how to attribute it, the permanent fix and the chapter.
Status: [TESTED-OFFLINE].
"""
SEV1_USD_DAY = 2_285.0
SEV2_USD_DAY = 500.0

PLAYBOOKS = {
    "leaked or misused credential": {
        "signal": "new or unexpected principal; top model; tokens at quota",
        "owner": "security on call + FinOps", "chapters": (47, 48, 52),
        "contain": ["disable the access key (iam update-access-key --status Inactive), or revoke the role's "
                    "sessions with a TokenIssueTime deny (containment.revoke_role_sessions)",
                    "if spend continues, raise the production block to fire now: lower the 5x AI cost budget "
                    "amount below today's spend (Chapter 48), knowing it stops all Bedrock in the account"],
        "attribute": "invocation logs by identity.arn and modelId for the window (LOGS_INSIGHTS_TOP_PRINCIPALS)",
        "fix": "rotate credentials; move the caller behind the gateway; approved-models SCP (Chapter 51)",
    },
    "retry storm": {
        "signal": "one feature's calls up, tokens per success up, error or throttle count up",
        "owner": "feature on call", "chapters": (26, 47),
        "contain": ["turn on the feature's circuit breaker or reduce client concurrency",
                    "cap retries per request to 1 with backoff and jitter"],
        "attribute": "Query 55.1 by usage type and principal; invocation logs grouped by errorCode",
        "fix": "idempotency key per invoice; retry budget per request (Chapter 26)",
    },
    "agent loop storm": {
        "signal": "agent principal; turns per task up; same tool repeated",
        "owner": "agent team", "chapters": (42,),
        "contain": ["lower the category's turn cap; tighten the gateway tool rate limit (Chapter 42)"],
        "attribute": "Query 42.1 runaway tasks; traces by task",
        "fix": "loop detector and per-task budget already cap cost; fix the tool or prompt that loops",
    },
    "routing slip": {
        "signal": "a feature's spend moves from one model to a pricier one at a deploy time",
        "owner": "feature on call", "chapters": (25, 51),
        "contain": ["roll back the routing table to the last approved version"],
        "attribute": "Query 55.1 by usage type (model) before and after the deploy; decision log",
        "fix": "routing changes go through the canary and the model checklist (Chapters 43, 51)",
    },
    "idle capacity": {
        "signal": "SageMaker AI or EC2 hours with no invocations; Provisioned Throughput unused",
        "owner": "ML platform", "chapters": (33, 35),
        "contain": ["scale the inference component to zero copies, or delete the endpoint after the owner confirms"],
        "attribute": "Query 55.1 by resource id; CloudWatch Invocations = 0",
        "fix": "scale-to-zero policy (Chapter 35); expiry tag on experiments; sandbox budget block (Chapter 48)",
    },
    "tenant surge": {
        "signal": "one tenant's daily cost >= 1.5 x its weekday baseline (Query 47.1)",
        "owner": "account team + feature owner", "chapters": (45, 47, 48),
        "contain": ["Standard plan: the gateway quota defers excess to batch automatically",
                    "Enterprise: confirm with the tenant before any action"],
        "attribute": "Query 47.1; tenant statement lines (Query 45.1)",
        "fix": "duplicate-submission guard; reprice if the volume is real (Chapter 50)",
    },
    "unit-cost regression": {
        "signal": "no spike; CPSO up >= 10% week over week (Query 49.1)",
        "owner": "feature owner", "chapters": (49, 51),
        "contain": ["none needed today"],
        "attribute": "decision log and deploy history for the week; tokens per success by model",
        "fix": "revert or accept with a decision-log entry",
    },
    "observability cost explosion": {
        "signal": "CloudWatch DataProcessing-Bytes or custom metrics up after a deploy",
        "owner": "platform", "chapters": (11,),
        "contain": ["lower the log level or sampling; remove high-cardinality dimensions"],
        "attribute": "Query 55.1 by product and usage type",
        "fix": "cardinality budget per service (Chapter 11)",
    },
}

LOGS_INSIGHTS_TOP_PRINCIPALS = (
    "fields identity.arn as principal, modelId\n"
    "| stats sum(input.inputTokenCount) as input_tokens, sum(output.outputTokenCount) as output_tokens, "
    "count(*) as calls by principal, modelId\n"
    "| sort output_tokens desc\n| limit 20")


def severity(excess_usd_per_hour):
    day = excess_usd_per_hour * 24
    return "SEV1" if day >= SEV1_USD_DAY else "SEV2" if day >= SEV2_USD_DAY else "SEV3"


def triage(signal):
    """signal: dict with keys detector, dimension ('principal', 'model', 'feature', 'tenant', 'resource',
    'cpso', 'product'), known_principal (bool), deploy_in_window (bool), errors_up (bool),
    excess_usd_per_hour. Returns (anomaly type, severity, playbook)."""
    d = signal.get("dimension")
    if d == "principal" and not signal.get("known_principal", True):
        kind = "leaked or misused credential"
    elif d == "principal" and "agent" in signal.get("principal", ""):
        kind = "agent loop storm"
    elif d == "model" and signal.get("deploy_in_window"):
        kind = "routing slip"
    elif d in ("feature", "principal", "model") and signal.get("errors_up"):
        kind = "retry storm"
    elif d == "resource":
        kind = "idle capacity"
    elif d == "tenant":
        kind = "tenant surge"
    elif d == "cpso":
        kind = "unit-cost regression"
    elif d == "product" and signal.get("product") == "AmazonCloudWatch":
        kind = "observability cost explosion"
    else:
        kind = "leaked or misused credential" if signal.get("excess_usd_per_hour", 0) * 24 >= SEV1_USD_DAY \
            else "unit-cost regression"
    return kind, severity(signal.get("excess_usd_per_hour", 0.0)), PLAYBOOKS[kind]


POSTMORTEM_FIELDS = ("anomaly type", "detector and detection latency", "time to contain", "excess cost",
                     "attributed to", "permanent fix", "new or changed detector, limit or checklist item",
                     "row added to Chapter 47's ANOMALIES")
