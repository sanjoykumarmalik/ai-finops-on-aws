# Chapter 47. Anomaly Detection

> **Field decision.** Which anomalies must be caught within an hour, and which can wait a day?

## 47.1 Detection is a latency budget

Every cost anomaly costs its excess rate multiplied by the time until someone acts. Detection methods differ mostly in that time:

| Method | What it watches | Latency to a notification | Price [MEASURED] |
|---|---|---|---|
| CloudWatch anomaly-detection alarm on `AWS/Bedrock` token metrics ("token alarm") | tokens per model, 5-minute periods | about 15 minutes [ILLUSTRATIVE] | USD 0.30 per alarm a month (billed as 3 alarm metrics) |
| AWS Budgets AI cost budget, daily | Bedrock token spend | about 5 minutes to reflect, 7 to 9 to notify, once the budget is crossed | free |
| [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger, daily per-tenant check (Query 47.1) | each tenant's daily cost | about 30 hours (CUR delivery plus the run) | about USD 2 a month in Athena scans |
| AWS Cost Anomaly Detection | net unblended cost by service | up to 24 hours (Cost Explorer data lags up to 24 hours; runs about 3 times a day) | free |

Two facts in this table are easy to miss.

- **A budget detects late when its headroom is large.** A daily budget at 150 percent of a normal day notifies only after the excess has used up the other 50 percent. Its latency is therefore headroom ÷ excess rate, plus about 10 minutes.
- **Cost Anomaly Detection needs history.** A new monitor needs 24 hours before it evaluates, and a new service needs 10 days of history. Since November 2025 it evaluates rolling 24-hour windows rather than calendar days.

## 47.2 Formulas 47.1 and 47.2

```
Formula 47.1  loss per event = excess USD per hour × min(natural duration, detection latency + response time)
Formula 47.2  expected annual loss = Σ over anomaly types  occurrences per year × loss per event
              (using, for each type, the fastest deployed method that can see it)
```

Response time is 30 minutes in this chapter: on call acknowledges and acts, or an automatic action fires ([Chapter 48](48-budgets-and-guardrails-on-spend.md)). An anomaly that no deployed method can see runs its natural course.

## 47.3 Worked example: six anomalies at CompanyASaaSProd

[`anomaly_economics.py`](../ch47-anomaly-detection/anomaly_economics.py) takes six anomaly types from CompanyASaaSProd's incident history and the book's own failure modes. Rates and frequencies are [ILLUSTRATIVE]; Bedrock token spend is about USD 13,700 a month after the changes in Chapters 38 to 43, or USD 457 a day.

- **Leaked key:** someone runs the top model at the account quota, USD 2,400 an hour.
- **Extraction retry storm:** a client bug resubmits failed invoices, USD 55 an hour.
- **Agent loop storm:** many tasks loop at once. [Chapter 42](42-controlling-agent-loops.md)'s per-task cap of USD 0.85 keeps it to USD 20 an hour, and it does not show at the service level, so Cost Anomaly Detection cannot see it.
- **Routing slip:** a configuration change sends extraction to a model 10 times the price, USD 150 an hour.
- **Idle GPU endpoint left running** after an experiment, USD 1.20 an hour. Token metrics cannot see it.
- **One tenant's volume doubles** because its integration resubmits every invoice, USD 8 an hour. It is only visible per tenant.

```bash
python3 ch47-anomaly-detection/anomaly_economics.py
```

```
Loss per event by detection method, USD (Formula 47.1) [ILLUSTRATIVE rates]

  anomaly                                   $/h      token alarm   AI cost budget   ledger (daily)   Cost Anomaly Detection
  leaked key: top model at quota          2,400            1,800            1,828          403,200                   58,800
  extraction retry storm                     55               41              265            1,678                    1,348
  agent loop storm (capped $0.85/task)       20               15              242              610                      960
  routing slip to a 10x model               150              112              328           50,400                    3,675
  idle GPU endpoint left running              1              864              864               37                       29
  one tenant's volume doubles                 8            5,760            5,760              244                    5,760

Expected annual loss (Formula 47.2):
  Cost Anomaly Detection                                                 $   43,178
  Cost Anomaly Detection + ledger (daily)                                $   20,414
  AI cost budget + Cost Anomaly Detection + ledger (daily)               $    2,772
  token alarm + Cost Anomaly Detection + ledger (daily)                  $    1,649
  token alarm + AI cost budget + Cost Anomaly Detection + ledger (daily) $    1,649
```

(Columns condensed for print.) Where a method cannot see an anomaly, the cell shows the anomaly's natural cost. The ledger column is large for the leaked key because the ledger does not see it at all: the key is not one of CompanyASaaSProd's principals, so its spend lands in `unattributed`, which the daily tenant check skips by design. [Chapter 12](12-joining-telemetry-to-the-bill.md)'s monthly unattributed alarm would see it, a month too late.

Three findings.

1. **Cost Anomaly Detection alone leaves USD 43,178 a year on the table.** More than half of that is the one anomaly it cannot see: a single tenant doubling, hidden inside a service total that grows anyway.
2. **The daily ledger check halves the remainder.** It is the only method that sees tenants, and tenants are how CompanyASaaSProd bills ([Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)).
3. **An hour-class detector removes almost all of the rest.** The free AI cost budget gets to USD 2,772. Token alarms get to USD 1,649, for USD 3.60 a month: six models, two metrics each, three alarm metrics per anomaly-detection alarm, at USD 0.10. Token alarms win on the slow anomalies, because the budget's 150 percent headroom delays it by hours when the excess is small.

The AI cost budget adds nothing to the expected loss once token alarms are in place. It stays, for two reasons outside Formula 47.2. It is the only one of the four that can **stop** spend ([Chapter 48](48-budgets-and-guardrails-on-spend.md)), and it watches Bedrock spend in dollars, so it still works when a model the alarms do not cover is called.

## 47.4 The decision

The answer to the field decision: **an anomaly must be caught within an hour when a day of it costs more than the threshold you are willing to lose in one event, and can wait a day otherwise.** CompanyASaaSProd sets the threshold at USD 500, a little more than one normal day of Bedrock token spend.

```
  leaked key: top model at quota         -> within 1 hour
  extraction retry storm                 -> within 1 hour
  agent loop storm (capped $0.85/task)   -> next day
  routing slip to a 10x model            -> within 1 hour
  idle GPU endpoint left running         -> next day
  one tenant's volume doubles            -> next day
```

The agent loop storm moved from the hour class to the day class because of Chapter 42. Without the per-task cap its rate would be USD 56 an hour (the unpruned USD 2.37 maximum per task), and a day of it would cost USD 1,372. **A spend control upstream is a detection decision too.**

CompanyASaaSProd's detection stack:

1. **Hour class:** token alarms on input and output tokens for every model in use, to the on-call SNS topic. A new model in the routing table gets its alarms in the same change ([Chapter 51](51-finops-governance-for-ai.md)'s model approval checklist).
2. **Hour-class backstop:** a daily AI cost budget at 150 percent of a normal day, to the same topic. [Chapter 48](48-budgets-and-guardrails-on-spend.md) decides where it also blocks.
3. **Day class:** Query 47.1 each morning after CUR delivery, and Cost Anomaly Detection on all services, with immediate notifications for anomalies of USD 100 or more.
4. **Each alert names an owner.** Token alarms go to the feature's on call; tenant anomalies go to the account team and the feature owner; Cost Anomaly Detection goes to FinOps, who route it.

The anomaly runbook at the end of the book turns this into steps.

## 47.5 Prove it in production

Query 47.1 compares each tenant's daily cost with the mean of the same weekday in the previous four weeks, and requires at least three of them. It flags days at 1.5 times the baseline or more, with at least USD 20 of excess. The same-weekday baseline matters for CompanyASaaSProd: weekend volume is 11 percent of the week ([Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md)), so a Monday compared with a Sunday is always an anomaly.

```sql
-- excerpt; full query in ch47-anomaly-detection/sql/47-01-tenant-daily-anomalies.sql
SELECT tenant_id, day, ROUND(cost, 2) AS cost_usd, ROUND(baseline, 2) AS baseline_usd,
       ROUND(cost / baseline, 2) AS ratio, ROUND(cost - baseline, 2) AS excess_usd
FROM base
WHERE weeks >= 3 AND cost >= ${ratio} * baseline AND cost - baseline >= ${min_excess}
ORDER BY excess_usd DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

The test `test_query_47_1_flags_spike` builds six weeks of daily costs for two tenants, multiplies CompanyD's last day by 2.2, and adds USD 500 of unattributed spend on the same day. The query flags CompanyD at ratio 2.2 and nothing else.

Two numbers tell you whether the stack is tuned:

- **precision:** the share of alerts that led to an action. Below one in three, on call stops reading them; raise `min_excess` or the band width.
- **escapes:** anomalies found later in the bill that no detector flagged. Each one is a new row in `ANOMALIES`, with its rate and the method that should have seen it.

## 47.6 Lab 47.1: Deploy the hour-class and day-class detectors

### Prerequisites

- An SNS topic for FinOps alerts, with a subscription for on call. Cost Anomaly Detection needs a topic policy that allows `costalerts.amazonaws.com` to publish.
- Bedrock in use in us-east-1, so `AWS/Bedrock` has `InputTokenCount` and `OutputTokenCount` per `ModelId`.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch47-anomaly-detection/iam-policy-lab-47-1.json`](../ch47-anomaly-detection/iam-policy-lab-47-1.json) allows:

- `cloudwatch:PutMetricAlarm`, `DescribeAlarms`, `DeleteAlarms` and `TagResource` on alarms named `bedrock-*-anomaly`;
- the Cost Anomaly Detection create actions on `*`, because the monitor does not exist yet; `GetAnomalies` and the delete actions are scoped to the account's `anomalymonitor/*` and `anomalysubscription/*` ARNs ([Appendix A](56-appendix-a-iam-policy-reference.md)).

### Execution

```python
import boto3, anomaly_setup as su
topic = "arn:aws:sns:us-east-1:111122223333:companyasaasprod-finops-alerts"
cw = boto3.client("cloudwatch", region_name="us-east-1")
for model in ("us.anthropic.claude-haiku-4-5-20251001-v1:0", "amazon.nova-lite-v1:0"):
    for metric in ("InputTokenCount", "OutputTokenCount"):
        print(su.token_alarm(cw, model, topic, metric=metric))
print(su.cad_monitor(boto3.client("ce", region_name="us-east-1"), topic))
```

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS. Whether the `ModelId` dimension carries the inference profile ID or the base model ID for profile calls is [UNTESTED]: check `list_metrics` in your account and use the values it returns.

### Expected output [SIMULATED OUTPUT]

```
bedrock-InputTokenCount-us.anthropic.claude-haiku-4-5-20251001-v1-0-anomaly
bedrock-OutputTokenCount-us.anthropic.claude-haiku-4-5-20251001-v1-0-anomaly
bedrock-InputTokenCount-amazon.nova-lite-v1-0-anomaly
bedrock-OutputTokenCount-amazon.nova-lite-v1-0-anomaly
('arn:aws:ce::111122223333:anomalymonitor/…', 'arn:aws:ce::111122223333:anomalysubscription/…')
```

The anomaly-detection model needs about two weeks of data before its band is useful. Until then the alarms are in `INSUFFICIENT_DATA`.

### Cost exposure

Four anomaly-detection alarms cost USD 1.20 a month. Cost Anomaly Detection is free.

### Cleanup

Delete the alarms with `delete_alarms`, and the subscription before the monitor (`delete_anomaly_subscription`, then `delete_anomaly_monitor`). Keep them if this is your production account.

## 47.7 Verification checklist

- [ ] Each known anomaly type has an excess rate, a frequency, and the methods that can see it.
- [ ] Anomalies whose one-day loss exceeds your threshold have a detector with latency under an hour.
- [ ] Every model in the routing table has token alarms, added in the same change that adds the model.
- [ ] A per-tenant daily check runs on the ledger with a same-weekday baseline.
- [ ] Cost Anomaly Detection covers all services, with an owner for each alert route.
- [ ] Alert precision and escapes are reviewed monthly.
