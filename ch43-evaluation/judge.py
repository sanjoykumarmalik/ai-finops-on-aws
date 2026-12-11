#!/usr/bin/env python3
"""Lab 43.1: judge sampled assistant answers, correct for judge error, and turn on agent online evaluation.

judge_answer()      one Converse call to the judge model with a fixed rubric; verdict PASS or FAIL
estimate()          Formula 43.2: corrected pass rate and its 95 percent interval from judge verdicts,
                    given the judge's sensitivity and specificity measured on human-labeled answers
calibrate()         sensitivity and specificity from (human label, judge verdict) pairs
create_online_eval() AgentCore Evaluations online configuration sampling a share of agent sessions
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import math

JUDGE_MODEL = "us.anthropic.claude-haiku-5-5"      # inference profile id; confirm with ListInferenceProfiles
RUBRIC = ("You grade an AP policy assistant. PASS only if the answer is correct and every claim is supported "
          "by the context. Reply with exactly PASS or FAIL.")


def judge_answer(brt, question, context, answer, model=JUDGE_MODEL):
    r = brt.converse(modelId=model, system=[{"text": RUBRIC}],
                     messages=[{"role": "user", "content": [{"text": f"Question: {question}\n\nContext:\n{context}"
                                                                     f"\n\nAnswer: {answer}"}]}],
                     inferenceConfig={"maxTokens": 5, "temperature": 0},
                     requestMetadata={"feature": "evaluation", "target": "assistant"})
    text = r["output"]["message"]["content"][0]["text"].strip().upper()
    return text.startswith("PASS"), r["usage"]


def calibrate(pairs):
    """pairs: iterable of (human_pass, judge_pass). Returns (sensitivity, specificity)."""
    tp = sum(h and j for h, j in pairs)
    pos = sum(h for h, _ in pairs)
    tn = sum((not h) and (not j) for h, j in pairs)
    neg = sum(not h for h, _ in pairs)
    return tp / pos, tn / neg


def estimate(verdicts, se, sp, z=1.96):
    n = len(verdicts)
    pj = sum(verdicts) / n
    j = se + sp - 1
    p = min(1.0, max(0.0, (pj + sp - 1) / j))
    half = z * math.sqrt(pj * (1 - pj) / n) / j
    return {"n": n, "judge_rate": pj, "corrected": p, "low": max(0.0, p - half), "high": min(1.0, p + half)}


def create_online_eval(control, role_arn, log_group, service_name, percent,
                       evaluators=("Builtin.GoalSuccessRate", "Builtin.Correctness")):
    return control.create_online_evaluation_config(
        onlineEvaluationConfigName="companyasaasprod_exception_agent_eval",
        description="Chapter 43: wrong-resolution monitoring",
        rule={"samplingConfig": {"samplingPercentage": float(percent)},
              "sessionConfig": {"sessionTimeoutMinutes": 15}},
        dataSourceConfig={"cloudWatchLogs": {"logGroupNames": [log_group], "serviceNames": [service_name]}},
        evaluators=[{"evaluatorId": e} for e in evaluators],
        outputConfig={"cloudWatchConfig": {"logGroupName": "/companyasaasprod/evaluations"}},
        evaluationExecutionRoleArn=role_arn, enableOnCreate=True,
        tags={"feature": "evaluation"})
