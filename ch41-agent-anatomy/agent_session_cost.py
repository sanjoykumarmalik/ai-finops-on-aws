#!/usr/bin/env python3
"""Lab 41.1: measure what one agent session costs, component by component.

1. enable    deliver the runtime's USAGE_LOGS (vCPU-hours and GB-hours per session, 1-second granularity) to a
             CloudWatch Logs log group.
2. invoke    run one exception through the agent with a known runtimeSessionId, then call StopRuntimeSession
             so that memory billing ends with the task instead of at the idle timeout (900 s default).
3. measure   Logs Insights sums usage per session; model tokens per session come from the agent's own
             Converse usage records, which it writes to its log group with the session id (Chapter 11).
4. price     Formula 41.1 with the Chapter 41 snapshot prices.
Usage-log field names follow the AgentCore Developer Guide ("AgentCore generated runtime observability data").
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import argparse
import json
import pathlib
import sys
import time
import uuid

import boto3

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import agent_anatomy as aa  # noqa: E402

USAGE_QUERY = """fields @timestamp
| filter ispresent(`session.id`)
| stats sum(`agent.runtime.vcpu.hours.used`) as vcpu_h, sum(`agent.runtime.memory.gb_hours.used`) as gb_h,
        max(elapsed_time_seconds) as elapsed_s by `session.id` as session_id"""

TOKEN_QUERY = """fields @timestamp
| filter event = 'model_call'
| stats sum(input_tokens) as input_tokens, sum(output_tokens) as output_tokens,
        sum(cache_read_tokens) as cache_read_tokens, count(*) as turns by session_id"""


def enable_usage_logs(logs, runtime_arn, log_group_arn, name="companyasaasprod-exception-agent-usage"):
    logs.put_delivery_source(name=name, resourceArn=runtime_arn, logType="USAGE_LOGS")
    dest = logs.put_delivery_destination(name=name + "-dest",
                                         deliveryDestinationConfiguration={"destinationResourceArn": log_group_arn})
    d = logs.create_delivery(deliverySourceName=name, deliveryDestinationArn=dest["deliveryDestination"]["arn"])
    return d["delivery"]["id"]


def invoke_and_stop(agentcore, runtime_arn, exception, session_id=None):
    """Run one task; the session id must be at least 33 characters."""
    sid = session_id or f"exc-{exception['exception_id']}-{uuid.uuid4().hex}"
    r = agentcore.invoke_agent_runtime(agentRuntimeArn=runtime_arn, runtimeSessionId=sid,
                                       payload=json.dumps(exception).encode())
    agentcore.stop_runtime_session(agentRuntimeArn=runtime_arn, runtimeSessionId=sid)
    return sid, r.get("statusCode")


def insights(logs, group, query, start, end, sleep=time.sleep):
    qid = logs.start_query(logGroupName=group, startTime=int(start), endTime=int(end), queryString=query)["queryId"]
    while True:
        r = logs.get_query_results(queryId=qid)
        if r["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
            break
        sleep(2)
    return [{f["field"]: f["value"] for f in row} for row in r.get("results", [])]


def session_costs(usage_rows, token_rows, p=None):
    """Join runtime usage and model tokens per session and price them."""
    p = p or aa.prices()
    tokens = {r["session_id"]: r for r in token_rows}
    out = []
    for u in usage_rows:
        t = tokens.get(u["session_id"], {})
        cost = {
            "runtime vCPU": float(u["vcpu_h"]) * p["vcpu_h"],
            "runtime memory": float(u["gb_h"]) * p["gb_h"],
            "model input": float(t.get("input_tokens", 0)) * p["in"],
            "model cached prefix": float(t.get("cache_read_tokens", 0)) * p["cache_read"],
            "model output": float(t.get("output_tokens", 0)) * p["out"],
        }
        out.append({"session_id": u["session_id"], "turns": int(t.get("turns", 0)),
                    "elapsed_s": float(u["elapsed_s"]), "cost": cost, "total": sum(cost.values())})
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime-arn", required=True)
    ap.add_argument("--usage-log-group", required=True, help="log group name receiving USAGE_LOGS")
    ap.add_argument("--agent-log-group", required=True, help="the agent's application log group")
    ap.add_argument("--enable", metavar="LOG_GROUP_ARN")
    ap.add_argument("exceptions", nargs="?", help="JSON list of sample exceptions to run")
    a = ap.parse_args()
    logs = boto3.client("logs", region_name="us-east-1")
    if a.enable:
        print("delivery", enable_usage_logs(logs, a.runtime_arn, a.enable))
    start = time.time() - 60
    if a.exceptions:
        core = boto3.client("bedrock-agentcore", region_name="us-east-1")
        for exc in json.loads(pathlib.Path(a.exceptions).read_text()):
            print("ran", *invoke_and_stop(core, a.runtime_arn, exc))
        print("usage logs can take up to 60 minutes to arrive; re-run without the file to measure")
    else:
        end = time.time()
        usage = insights(logs, a.usage_log_group, USAGE_QUERY, start - 86_400, end)
        toks = insights(logs, a.agent_log_group, TOKEN_QUERY, start - 86_400, end)
        for s in session_costs(usage, toks):
            parts = ", ".join(f"{k} ${v:.5f}" for k, v in s["cost"].items())
            print(f"{s['session_id']}: {s['turns']} turns, {s['elapsed_s']:.0f} s, ${s['total']:.4f} ({parts})")
