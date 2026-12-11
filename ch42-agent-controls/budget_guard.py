#!/usr/bin/env python3
"""Lab 42.1: enforce a per-task budget, a turn cap and loop detection inside the agent loop.

TaskBudget prices each Converse response from its usage block (input, output, cache read and cache write
tokens) and each tool call, and stops the task when any limit is reached:
  max_usd     Formula 42.2's bound for the category (Chapter 42 table)
  max_turns   the category's cap
  repeats     the same tool with the same arguments 3 times in the last 6 calls -> loop
On a stop the loop returns an escalation with the reason, so the exception goes to a person with the
agent's notes instead of failing silently.

create_tool_rate_limit() adds an AgentCore Gateway rate limit per tool: a fleet-level backstop against a
loop storm (many tasks looping at once), not a per-task budget.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import collections
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import agent_controls as ac  # noqa: E402

MODEL = "us.anthropic.claude-haiku-4-5-20251001-v1:0"


class TaskBudget:
    def __init__(self, max_usd, max_turns, prices=None, window=6, repeats=3):
        self.p = prices or ac.prices()
        self.max_usd, self.max_turns = max_usd, max_turns
        self.window, self.repeats = window, repeats
        self.spent, self.turns = 0.0, 0
        self.recent = collections.deque(maxlen=window)

    def record_model(self, usage):
        self.turns += 1
        self.spent += (usage.get("inputTokens", 0) * self.p["in"] + usage.get("outputTokens", 0) * self.p["out"]
                       + usage.get("cacheReadInputTokens", 0) * self.p["cache_read"]
                       + usage.get("cacheWriteInputTokens", 0) * self.p["cache_write"])
        return self.check()

    def record_tool(self, name, args):
        self.spent += self.p["gateway"]
        key = hashlib.sha256(f"{name}:{json.dumps(args, sort_keys=True)}".encode()).hexdigest()
        self.recent.append(key)
        if self.recent.count(key) >= self.repeats:
            return f"loop: {name} called {self.repeats} times with the same arguments"
        return self.check()

    def check(self):
        if self.spent >= self.max_usd:
            return f"budget: ${self.spent:.4f} of ${self.max_usd:.2f}"
        if self.turns >= self.max_turns:
            return f"turn cap: {self.turns}"
        return None


def run_task(brt, exception, tools, call_tool, budget, system="You resolve AP invoice exceptions.",
             max_tokens=ac.WORST["max_tokens"]):
    """A Converse tool loop with the budget enforced after every model turn and tool call."""
    messages = [{"role": "user", "content": [{"text": json.dumps(exception)}]}]
    while True:
        r = brt.converse(modelId=MODEL, system=[{"text": system}, {"cachePoint": {"type": "default"}}],
                         messages=messages, toolConfig={"tools": tools},
                         inferenceConfig={"maxTokens": max_tokens},
                         requestMetadata={"feature": "exception-agent", "exception_id": exception["exception_id"]})
        msg = r["output"]["message"]
        messages.append(msg)
        stop = budget.record_model(r["usage"])
        if r["stopReason"] != "tool_use":
            return {"status": "finished", "turns": budget.turns, "usd": budget.spent, "answer": msg["content"]}
        if stop:
            return {"status": "escalated", "reason": stop, "turns": budget.turns, "usd": budget.spent}
        results = []
        for block in msg["content"]:
            if "toolUse" in block:
                tu = block["toolUse"]
                stop = budget.record_tool(tu["name"], tu["input"])
                if stop:
                    return {"status": "escalated", "reason": stop, "turns": budget.turns, "usd": budget.spent}
                out = call_tool(tu["name"], tu["input"])[: ac.WORST["tool_result_cap"] * ac.CHARS_PER_TOKEN]
                results.append({"toolResult": {"toolUseId": tu["toolUseId"], "content": [{"text": out}]}})
        messages.append({"role": "user", "content": results})


def create_tool_rate_limit(control, gateway_id, per_minute):
    """One Gateway rate-limit rule per tool name: {tool: requests per minute}."""
    return control.create_gateway_rate_limit(
        gatewayIdentifier=gateway_id, rateLimitId="companyasaasprod-tool-backstop",
        description="Backstop against loop storms (Chapter 42)", dimensionKeys=["toolName"],
        entries=[{"dimensions": {"toolName": t}, "requests": [{"rate": float(n), "period": "minute"}]}
                 for t, n in per_minute.items()])
