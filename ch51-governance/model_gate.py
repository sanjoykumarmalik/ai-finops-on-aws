#!/usr/bin/env python3
"""Policy as code for model approval (Chapter 51).

check_model()     the model approval checklist as machine checks; returns the items still missing
approved_scp()    an SCP that denies Bedrock inference on any model not in the approved list
attach()          creates the SCP and attaches it to one target (start with the sandbox OU)
The checklist ties each item to the chapter that made it necessary:
  price rows in the pricing snapshot (Chapter 6)        paired evaluation and canary plan (Chapters 22, 43)
  token alarms for the model (Chapter 47)               routing entry with a rollback model (Chapter 25)
  inference profile geography allowed (Chapter 29)      decision-log entry with expected effect (Chapter 46)
  security sign-off for third-party terms               the model is in the approved SCP list
Status: [TESTED-OFFLINE]; SCP behaviour with application inference profiles is [UNTESTED].
"""
import json

GEOGRAPHIES = ("us.", "global.")          # Chapter 29: CompanyASaaSProd stays in US geography (global for Haiku 4.5 only)
SCP_MAX_CHARS = 5_120                    # AWS Organizations SCP size quota


def check_model(model_id, evidence):
    """evidence: dict of facts gathered by the pipeline. Returns a list of missing items (empty = approvable)."""
    missing = []
    if not evidence.get("price_rows"):
        missing.append("price rows in the pricing snapshot (Chapter 6)")
    if not evidence.get("eval_report"):
        missing.append("paired evaluation report (Chapter 22)")
    if not evidence.get("canary_plan"):
        missing.append("canary plan with judge and stop rule (Chapter 43)")
    alarms = set(evidence.get("alarms", []))
    for m in ("InputTokenCount", "OutputTokenCount"):
        if f"bedrock-{m}-{model_id.replace(':', '-')}-anomaly" not in alarms:
            missing.append(f"token alarm {m} (Chapter 47)")
    if not evidence.get("rollback_model"):
        missing.append("routing entry with a rollback model (Chapter 25)")
    if not model_id.startswith(GEOGRAPHIES) and not evidence.get("regional_ok"):
        missing.append("inference profile geography (Chapter 29)")
    if not evidence.get("decision_id"):
        missing.append("decision-log entry with expected unit-cost effect (Chapter 46)")
    if evidence.get("third_party") and not evidence.get("security_signoff"):
        missing.append("security sign-off on the provider's terms")
    return missing


def _base(model_id):
    """'us.anthropic.claude-haiku-4-5-20251001-v1:0' -> 'anthropic.claude-haiku-4-5-20251001-v1:0'."""
    parts = model_id.split(".")
    return ".".join(parts[1:]) if parts[0] in ("us", "eu", "apac", "global") else model_id


def approved_scp(model_ids):
    resources = set()
    for m in model_ids:
        resources.add(f"arn:aws:bedrock:*::foundation-model/{_base(m)}")
        if m != _base(m):
            resources.add(f"arn:aws:bedrock:*:*:inference-profile/{m}")
    resources.add("arn:aws:bedrock:*:*:application-inference-profile/*")   # resolve to models listed above
    # provisioned-model, custom-model-deployment, imported-model and prompt-router ARNs are denied: add yours here
    doc = {"Version": "2012-10-17", "Statement": [{
        "Sid": "OnlyApprovedModels", "Effect": "Deny",
        # Not CreateModelInvocationJob: it is also authorized against the job ARN, so a NotResource list of models would deny
        # every batch job. Batch jobs run under a service role whose own policy names the models (Chapter 28).
        "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
        "NotResource": sorted(resources)}]}
    text = json.dumps(doc, separators=(",", ":"))
    if len(text) > SCP_MAX_CHARS:
        raise ValueError(f"SCP is {len(text)} characters; the limit is {SCP_MAX_CHARS}")
    return text


def attach(org, scp_text, target_id, name="companyasaasprod-approved-models"):
    pid = org.create_policy(Name=name, Description="Chapter 51: Bedrock inference only on approved models",
                            Type="SERVICE_CONTROL_POLICY", Content=scp_text)["Policy"]["PolicySummary"]["Id"]
    org.attach_policy(PolicyId=pid, TargetId=target_id)
    return pid
