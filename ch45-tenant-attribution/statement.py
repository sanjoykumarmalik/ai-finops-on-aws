#!/usr/bin/env python3
"""Lab 45.1: run Query 45.1 in Athena and write one statement per tenant to S3.

Each statement lists the tenant's lines, the tenant's outcomes and cost per outcome, and a reconciliation
footer: all tenants + unattributed + excluded = the AI account's CUR total for the month. A statement is
published only if the reconciliation difference is under one cent.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import collections
import time


def athena_rows(athena, sql, workgroup, sleep=time.sleep):
    qid = athena.start_query_execution(QueryString=sql, WorkGroup=workgroup)["QueryExecutionId"]
    while True:
        st = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]["State"]
        if st in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        sleep(2)
    if st != "SUCCEEDED":
        raise RuntimeError(f"Athena query {st}")
    rows, token = [], None
    while True:
        kw = {"QueryExecutionId": qid, **({"NextToken": token} if token else {})}
        r = athena.get_query_results(**kw)
        data = [[c.get("VarCharValue") for c in row["Data"]] for row in r["ResultSet"]["Rows"]]
        rows += data[1:] if not rows else data
        token = r.get("NextToken")
        if not token:
            return rows


def render(rows, period, cur_total, outcomes):
    """rows: [tenant_id, line, cost_usd]. Returns {tenant: text} and the reconciliation difference."""
    by = collections.defaultdict(list)
    for t, line, cost in rows:
        by[t].append((line, float(cost)))
    grand = sum(c for lines in by.values() for _, c in lines)
    diff = round(grand - cur_total, 4)
    out = {}
    for t, lines in by.items():
        if t in ("unattributed",) or t.startswith("excluded"):
            continue
        total = sum(c for _, c in lines)
        body = [f"CompanyASaaSProd AI cost statement, {t}, {period} (USD)"]
        body += [f"  {line:40s} {c:12,.2f}" for line, c in sorted(lines)]
        body.append(f"  {'total':40s} {total:12,.2f}")
        if outcomes.get(t):
            body.append(f"  {'successful outcomes':40s} {outcomes[t]:12,d}")
            body.append(f"  {'cost per successful outcome':40s} {total / outcomes[t]:12.5f}")
        body.append(f"  reconciliation: all tenants + unattributed {sum(c for _, c in by.get('unattributed', [])):,.2f} "
                    f"+ excluded = CUR {cur_total:,.2f} (difference {diff:+.2f})")
        out[t] = "\n".join(body)
    return out, diff


def publish(s3, bucket, period, statements, diff):
    if abs(diff) >= 0.01:
        raise ValueError(f"statement does not reconcile to CUR: {diff:+.4f}")
    keys = []
    for t, text in statements.items():
        key = f"tenant-statements/period={period}/{t}.txt"
        s3.put_object(Bucket=bucket, Key=key, Body=text.encode(), ServerSideEncryption="aws:kms")
        keys.append(key)
    return keys
