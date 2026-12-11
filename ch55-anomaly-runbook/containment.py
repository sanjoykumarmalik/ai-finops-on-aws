#!/usr/bin/env python3
"""Lab 55.1: containment actions for the most common SEV1 and SEV2 anomalies. Every function is dry-run by
default and returns what it would do; pass apply=True to act.

disable_access_key()     IAM user access key -> Inactive (reversible with Status=Active)
revoke_role_sessions()   inline deny-all on a role for sessions issued before now, the same policy the IAM
                         console's "Revoke active sessions" adds; new sessions still work after the fix
stop_batch_job()         stop a runaway Bedrock batch inference job
scale_to_zero()          set an inference component's copy count to 0 (Chapter 35); the endpoint stays
top_principals()         Logs Insights over the invocation log group: tokens by principal and model in the window
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import datetime as dt
import json
import time

from runbook import LOGS_INSIGHTS_TOP_PRINCIPALS


def disable_access_key(iam, user, key_id, apply=False):
    if apply:
        iam.update_access_key(UserName=user, AccessKeyId=key_id, Status="Inactive")
    return f"{'disabled' if apply else 'would disable'} access key {key_id} of {user}"


def revoke_policy(now):
    return {"Version": "2012-10-17", "Statement": [{
        "Effect": "Deny", "Action": "*", "Resource": "*",
        "Condition": {"DateLessThan": {"aws:TokenIssueTime": now.strftime("%Y-%m-%dT%H:%M:%SZ")}}}]}


def revoke_role_sessions(iam, role, now=None, apply=False):
    now = now or dt.datetime.now(dt.timezone.utc)
    doc = revoke_policy(now)
    if apply:
        iam.put_role_policy(RoleName=role, PolicyName="AWSRevokeOlderSessions", PolicyDocument=json.dumps(doc))
    return doc


def stop_batch_job(bedrock, job_arn, apply=False):
    if apply:
        bedrock.stop_model_invocation_job(jobIdentifier=job_arn)
    return f"{'stopped' if apply else 'would stop'} {job_arn}"


def scale_to_zero(sm, component, apply=False):
    if apply:
        sm.update_inference_component_runtime_config(InferenceComponentName=component,
                                                     DesiredRuntimeConfig={"CopyCount": 0})
    return f"{'scaled' if apply else 'would scale'} {component} to 0 copies"


def top_principals(logs, log_group, start, end, sleep=time.sleep):
    qid = logs.start_query(logGroupName=log_group, startTime=int(start.timestamp()), endTime=int(end.timestamp()),
                           queryString=LOGS_INSIGHTS_TOP_PRINCIPALS)["queryId"]
    while True:
        r = logs.get_query_results(queryId=qid)
        if r["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
            break
        sleep(1)
    return [{f["field"]: f["value"] for f in row} for row in r.get("results", [])]
