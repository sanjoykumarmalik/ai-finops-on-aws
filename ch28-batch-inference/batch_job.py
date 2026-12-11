#!/usr/bin/env python3
"""Run a deadline-bound Bedrock batch job for CompanyASaaSProd's weekend extraction, with on-demand fallback.
Chapter 28.

  write_jsonl()   Converse-type records with recordId = trace_id. Do not rely on per-record request
                  metadata: the recordId is the join key from batch output to Chapter 12's ledger.
  submit()        CreateModelInvocationJob, modelInvocationType Converse, timeoutDurationInHours
                  (24 to 168; default 24), tags for cost allocation (Chapter 9).
  at_fallback()   at the fallback time: if the job is not Completed, StopModelInvocationJob, then
                  return the recordIds that have no successful output so the caller sends them on
                  demand. Records with an error object are re-driven on demand too.
  parse_output()  reads output JSONL lines: modelOutput on success, error on failure. Record order in
                  the output is not guaranteed to match the input.

Status: [TESTED-OFFLINE] with botocore Stubber and fixture output; [UNTESTED] live.
"""
import json

TERMINAL = {"Completed", "Failed", "Stopped", "Expired", "PartiallyCompleted"}


def record(trace_id, document_text, system_text, max_tokens=1300):
    return {"recordId": trace_id,
            "modelInput": {"system": [{"text": system_text}],
                           "messages": [{"role": "user", "content": [{"text": document_text}]}],
                           "inferenceConfig": {"maxTokens": max_tokens, "temperature": 0}}}


def write_jsonl(records):
    return "\n".join(json.dumps(r, separators=(",", ":")) for r in records) + "\n"


def submit(br, *, name, role_arn, model_id, input_uri, output_uri, timeout_hours=24, token=None):
    if not 24 <= timeout_hours <= 168:
        raise ValueError("timeoutDurationInHours must be 24 to 168")
    r = br.create_model_invocation_job(
        jobName=name, roleArn=role_arn, modelId=model_id, modelInvocationType="Converse",
        clientRequestToken=token or name, timeoutDurationInHours=timeout_hours,
        inputDataConfig={"s3InputDataConfig": {"s3Uri": input_uri, "s3InputFormat": "JSONL"}},
        outputDataConfig={"s3OutputDataConfig": {"s3Uri": output_uri}},
        tags=[{"key": "app", "value": "companyasaasprod"}, {"key": "feature", "value": "extraction"},
              {"key": "plan", "value": "starter-growth-weekend"}])
    return r["jobArn"]


def parse_output(lines):
    ok, failed = {}, {}
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        if "error" in r:
            failed[r["recordId"]] = r["error"]
        else:
            ok[r["recordId"]] = r["modelOutput"]
    return ok, failed


def at_fallback(br, job_arn, submitted_ids, output_lines):
    """Stop an unfinished job and list the records to send on demand."""
    job = br.get_model_invocation_job(jobIdentifier=job_arn)
    stopped = False
    if job["status"] not in TERMINAL:
        br.stop_model_invocation_job(jobIdentifier=job_arn)
        stopped = True
    ok, failed = parse_output(output_lines)
    redrive = sorted(set(submitted_ids) - set(ok))
    return {"status": job["status"], "stopped": stopped, "succeeded": len(ok), "errors": len(failed),
            "redrive_on_demand": redrive, "fallback_share": len(redrive) / len(submitted_ids)}
