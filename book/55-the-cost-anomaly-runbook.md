# Chapter 55. The Cost Anomaly Runbook

> **Field decision.** When an AI cost alert fires, what does on call do, in what order, and when is it over?

## 55.1 A runbook is a latency budget, again

[Chapter 47](47-anomaly-detection.md) priced detection by its latency. Every minute between an alert and a containment action costs the anomaly's excess rate. This runbook exists to make that minute short and the same every time, at 3 a.m., for someone who did not build the system.

It has six steps:

1. **Detect:** an alert fires.
2. **Triage:** decide the severity and the anomaly type.
3. **Contain:** stop the excess.
4. **Attribute:** find who or what caused it.
5. **Fix:** make the permanent change.
6. **Learn:** update the detectors, limits and checklists so the next one is cheaper.

The first three are time-critical; the last three are not. On call should never attribute before containing a SEV1.

## 55.2 Formula 55.1: severity

```
projected loss = excess USD per hour × 24
SEV1  projected loss ≥ USD 2,285  (Chapter 48's production block level, 5 × a normal day)  page now, contain in 30 minutes
SEV2  projected loss ≥ USD 500    (Chapter 47's hour-class threshold)                      page now, contain in 4 hours
SEV3  otherwise                                                                            next business day
```

The thresholds are not new: they are the levels Chapters 47 and 48 already chose. Applied to [Chapter 47](47-anomaly-detection.md)'s anomaly types:

| Anomaly | Excess per hour | Severity |
|---|---|---|
| leaked key, top model at quota | USD 2,400 | SEV1 |
| routing slip to a 10× model | USD 150 | SEV1 |
| extraction retry storm | USD 55 | SEV2 |
| agent loop storm (capped) | USD 20 | SEV3 |
| one tenant's volume doubles | USD 8 | SEV3 |
| idle GPU endpoint | USD 1.20 | SEV3 |

This matches [Chapter 47](47-anomaly-detection.md)'s split between the hour class and the day class, as it should. The excess rate comes from the alert itself:

- a token alarm's tokens per minute × the model's price;
- the AI cost budget's spend since midnight;
- Cost Anomaly Detection's impact estimate.

## 55.3 The six steps

### Step 1: Detect

One of four detectors fires ([Chapter 47](47-anomaly-detection.md)): a token alarm, the AI cost budget, the daily tenant check (Query 47.1), or Cost Anomaly Detection. A fifth source is the weekly digest ([Chapter 49](49-showback.md)), for unit-cost regressions that never spike.

### Step 2: Triage (5 minutes)

Answer three questions from the alert and the first query:

1. **How fast is it burning?** That gives the severity (Formula 55.1).
2. **Which dimension moved?** Principal, model, feature, tenant, resource or product. Within the first hours the CUR has not caught up, so use the invocation logs:

   ```
   fields identity.arn as principal, modelId
   | stats sum(input.inputTokenCount) as input_tokens, sum(output.outputTokenCount) as output_tokens,
           count(*) as calls by principal, modelId
   | sort output_tokens desc
   | limit 20
   ```

   After a day, use Query 55.1.
3. **Is the principal one of ours, and was there a deploy in the window?**

`runbook.triage()` turns the answers into an anomaly type, a severity and a playbook.

### Step 3: Contain

| Anomaly | Containment | Reversible? |
|---|---|---|
| leaked or misused credential | disable the access key, or revoke the role's older sessions (Lab 55.1); if spend continues, lower the 5× budget below today's spend so the Bedrock block fires now ([Chapter 48](48-budgets-and-guardrails-on-spend.md)) | yes |
| retry storm | circuit breaker or lower client concurrency; cap retries at 1 with backoff | yes |
| agent loop storm | lower the category's turn cap; tighten the gateway tool rate limit ([Chapter 42](42-controlling-agent-loops.md)) | yes |
| routing slip | roll the routing table back to the last approved version | yes |
| idle capacity | scale the inference component to zero copies; delete only after the owner confirms | scale: yes; delete: no |
| tenant surge | Standard plan: the gateway already defers to batch; Enterprise: call the tenant first | yes |
| unit-cost regression | none today | |
| observability explosion | lower log level or sampling; drop high-cardinality dimensions ([Chapter 11](11-application-telemetry.md)) | yes |

**Every containment action in the table is reversible except deleting an endpoint.** On call does not need approval for a reversible action during a SEV1 or SEV2; that is [Chapter 51](51-finops-governance-for-ai.md)'s rule for reversible decisions. Revoking sessions and blocking Bedrock also stop legitimate work, which is why those two actions are reserved for SEV1.

### Step 4: Attribute

Query 55.1 compares hourly CUR cost in the anomaly window with the same hours one week earlier. It groups by product, usage type, IAM principal, tenant tag and resource, and ranks the rows by increase:

```sql
-- excerpt; full query in ch55-anomaly-runbook/sql/55-01-what-changed.sql
SELECT product, usage_type, principal, tenant, resource,
       ROUND(SUM(CASE WHEN period = 'now' THEN cost ELSE 0 END), 2) AS cost_now,
       ROUND(SUM(CASE WHEN period = 'before' THEN cost ELSE 0 END), 2) AS cost_week_before,
       ROUND(SUM(CASE WHEN period = 'now' THEN cost ELSE -cost END), 2) AS increase
FROM w GROUP BY 1, 2, 3, 4, 5
HAVING SUM(CASE WHEN period = 'now' THEN cost ELSE -cost END) >= ${min_increase}
ORDER BY increase DESC LIMIT ${top_n};
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

The excess cost of the incident is the sum of `increase` over the rows the anomaly explains. It goes on the incident record and, for a tenant-caused anomaly, into the conversation about who pays ([Chapter 50](50-chargeback-and-pricing-ai-features.md)).

### Step 5: Fix

The permanent fix is a change in the system, not in the alert. Each playbook names one:

- rotate credentials and put the caller behind the gateway;
- add an idempotency key per invoice;
- fix the looping tool;
- route changes only through the canary and the model checklist;
- add a scale-to-zero policy and expiry tags;
- add a duplicate-submission guard;
- set a cardinality budget per service.

Each fix goes through [Chapter 51](51-finops-governance-for-ai.md)'s decision rights like any other change.

### Step 6: Learn

The postmortem has eight fields:

1. anomaly type;
2. detector and detection latency;
3. time to contain;
4. excess cost;
5. what it was attributed to;
6. the permanent fix;
7. the new or changed detector, limit or checklist item;
8. a row added to or updated in [Chapter 47](47-anomaly-detection.md)'s `ANOMALIES` table.

The last field is what turns incidents into better numbers. [Chapter 47](47-anomaly-detection.md)'s rates and frequencies were [ILLUSTRATIVE] because CompanyASaaSProd had no history. After a year of postmortems they are measured, and Formulas 47.2 and 48.1 can be recomputed on real data.

## 55.4 Worked example: a leaked key at 02:10

At 02:10 Eastern, the Sonnet 5.5 output-token alarm fires. Its value implies USD 2,400 an hour of excess, so the incident is SEV1.

1. **Triage (02:14).** The Logs Insights query shows 91 percent of Sonnet output tokens from `user/ci-bot`, an IAM user that has never called Bedrock. The principal is unknown, and there was no deploy. `triage()` returns "leaked or misused credential".
2. **Contain (02:19).** On call disables the key with `containment.disable_access_key(..., apply=True)`, and the token rate drops within a minute. Excess so far is about USD 840 (21 minutes at USD 2,400 an hour). Had the page been missed, [Chapter 48](48-budgets-and-guardrails-on-spend.md)'s 5× budget block would have fired once the day's AI spend passed USD 2,285, roughly an hour after the first call plus the budget's data refresh delay. That is why the token alarm, not the budget, is the first line.
3. **Attribute (next morning).** The invocation logs show the key's calls from 01:58. Query 55.1, run the next day, confirms USD 850 of excess on one usage type and one principal.
4. **Fix.** The key came from a CI pipeline variable. CI moves to role-based credentials, and `ci-bot` is deleted. The approved-models SCP ([Chapter 51](51-finops-governance-for-ai.md)) gets a test that an unapproved caller cannot reach Sonnet from the CI account.
5. **Learn.** The leaked-key row in `ANOMALIES` keeps its rate and gets a measured detection latency of 12 minutes, below the 15 minutes assumed.

The figures are [ILLUSTRATIVE], shaped like [Chapter 47](47-anomaly-detection.md)'s leaked-key case.

## 55.5 The decision

The answer to the field decision: **triage by projected 24-hour loss, contain before you attribute, use only reversible containment without approval, and end the incident with a postmortem that changes a detector, a limit or a checklist.** An incident is over when the excess has stopped and the postmortem's last two fields are filled in. Closing the page does not end it.

## 55.6 Lab 55.1: Containment actions in dry run

### Prerequisites

- On-call credentials in the AI account with the permissions below.
- The invocation log group (here `/companyasaasprod/bedrock/invocations`).
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch55-anomaly-runbook/iam-policy-lab-55-1.json`](../ch55-anomaly-runbook/iam-policy-lab-55-1.json) allows:

- `iam:UpdateAccessKey` on users and `iam:PutRolePolicy` on `companyasaasprod-*` roles;
- `bedrock:StopModelInvocationJob` on batch jobs;
- `sagemaker:UpdateInferenceComponentRuntimeConfig` on inference components;
- `logs:StartQuery` and `logs:GetQueryResults` on the invocation log group.

Grant the IAM actions to on call through a break-glass role, not a standing one.

### Execution

```python
import boto3, datetime as dt, containment as ct, runbook as rb
now = dt.datetime.now(dt.timezone.utc)
print(ct.top_principals(boto3.client("logs"), "/companyasaasprod/bedrock/invocations", now - dt.timedelta(hours=2), now)[:3])
print(rb.triage({"dimension": "principal", "known_principal": False, "excess_usd_per_hour": 2400})[:2])
print(ct.disable_access_key(boto3.client("iam"), "ci-bot", "AKIAEXAMPLE0000000001"))           # dry run
print(ct.revoke_role_sessions(boto3.client("iam"), "companyasaasprod-gateway"))                  # dry run
```

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS. All actions are dry run unless `apply=True`.

### Expected output [SIMULATED OUTPUT]

```
[{'principal': 'arn:aws:iam::111122223333:user/ci-bot', 'modelId': 'us.anthropic.claude-sonnet-5-5', 'output_tokens': '9120400', ...}]
('leaked or misused credential', 'SEV1')
would disable access key AKIAEXAMPLE0000000001 of ci-bot
{'Version': '2012-10-17', 'Statement': [{'Effect': 'Deny', 'Action': '*', 'Resource': '*', 'Condition': {'DateLessThan': {'aws:TokenIssueTime': '2026-12-10T07:10:00Z'}}}]}
```

### Cost exposure

Logs Insights charges per GB scanned (USD 0.005 per GB on the pricing date); two hours of CompanyASaaSProd's invocation logs is well under a gigabyte. The dry runs cost nothing.

Applied for real, the actions stop work: revoking a role's sessions stops every current caller of that role until it gets new credentials. Rehearse them in a sandbox account (a game day), not in production.

### Cleanup

To undo a rehearsal: set the key back to `Active`, delete the `AWSRevokeOlderSessions` inline policy, and set the component's copy count back.

## 55.7 Verification checklist

- [ ] Severity thresholds are the same numbers as the detection ([Chapter 47](47-anomaly-detection.md)) and block ([Chapter 48](48-budgets-and-guardrails-on-spend.md)) levels.
- [ ] Every known anomaly type has a playbook with an owner, containment, attribution and a permanent fix.
- [ ] On call can run every reversible containment action without approval, through a break-glass role.
- [ ] The invocation-log query is saved and works before the first incident; Query 55.1 is ready for the next day.
- [ ] Every incident ends with a postmortem that updates a detector, a limit or a checklist, and [Chapter 47](47-anomaly-detection.md)'s anomaly table.
- [ ] Containment is rehearsed in a sandbox at least twice a year.
