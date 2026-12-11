# Chapter 52. Security and Compliance Costs

> **Field decision.** Which security controls are non-negotiable, and how are they funded?

## 52.1 Security is not a discretionary line

FinOps reviews tend to treat security spend as something to optimize like any other line. That goes wrong in two directions:

- **Required controls get cut,** because nobody priced the breach or the lost contract.
- **Expensive extras get bought,** because "security" ended the discussion before anyone asked what the risk was.

This chapter prices every security and compliance control CompanyASaaSProd runs or was asked to run, then sorts them with one rule.

Several of these costs were decided in earlier chapters, and this chapter collects them:

- US-geography inference for Starter tenants ([Chapter 29](29-cross-region-inference-and-region-economics.md));
- guardrails ([Chapter 30](30-guardrails-security-controls-and-their-cost.md));
- keeping the GL classifier in a VPC ([Chapter 31](31-sagemaker-ai-inference-options.md));
- VPC endpoints instead of a NAT path ([Chapter 44](44-allocating-shared-platform-costs.md)).

## 52.2 Formula 52.1: classifying a control

| Class | Test | Funding |
|---|---|---|
| **required** | a law, a contract or the audit scope requires it | non-negotiable; in COGS for every tenant |
| **justified** | annual cost < annual expected loss it avoids (probability × impact) | fund it; in COGS for every tenant |
| **tenant ask** | one tenant's contract requires it | Formula 50.2: price it if its floor is material, absorb it otherwise |
| otherwise | | do not buy it; prevent the risk another way if one exists |

"In COGS" matters. A non-negotiable control is part of what an outcome costs, so it sits inside CPSO and inside [Chapter 50](50-chargeback-and-pricing-ai-features.md)'s price floor. It must never become a separate "security tax" line that a feature team can argue away in a budget review.

## 52.3 Worked example: CompanyASaaSProd's controls

[`security_costs.py`](../ch52-security-cost/security_costs.py) prices each control from the `batch7` Price List snapshot, or carries the cost from the chapter that decided it.

The snapshot prices are:

- KMS: USD 1 per key version a month, USD 0.03 per 10,000 requests;
- CloudTrail data events: USD 1 per million;
- CloudWatch Logs: USD 0.50 per GB ingested, USD 0.03 per GB-month stored;
- Comprehend PII detection, tiered.

Volumes and risk numbers are [ILLUSTRATIVE].

```bash
python3 ch52-security-cost/security_costs.py
```

```
Security and compliance controls, USD per month [prices MEASURED; volumes ILLUSTRATIVE]

  KMS key per data class, S3 Bucket Keys                           12.14   non-negotiable           SOC 2 scope and every DPA
  invocation-log metadata, 90 days (Chapter 44 pool)               31.15   non-negotiable           audit trail and Chapter 12 ledger
  CloudTrail S3 data events on the invoice bucket                   4.80   non-negotiable           who read which invoice
  US-geography inference for Starter tenants (Chapter 29)         382.00   non-negotiable           DPA v3 until v4 is signed
  VPC endpoints, no public path (Chapters 31, 44)                 174.21   non-negotiable           network policy in the SOC 2 scope
  guardrails: prompt attack + assistant policies (Chapter 30)     804.00   fund (pays for itself)   avoids ~USD 24,000/yr
  assistant text logged 30 days for the judge (Chapter 43)          0.64   fund (pays for itself)   avoids ~USD 2,000/yr
  extraction text logged 7 years                                  108.72   reject                   copies invoice PII the archive already keeps
  KMS key per tenant, all tenants                               1,245.14   reject                   avoids ~USD 500/yr
  KMS key for CompanyB only (contract)                              3.00   absorbed                 CompanyB's DPA
  Comprehend DetectPiiEntities on all attribution metadata        422.64   reject                   avoids ~USD 1,000/yr
  Comprehend ContainsPiiEntities on a 1% sample                     0.08   fund (pays for itself)   avoids ~USD 300/yr

  funded controls: USD 1,412.02/month = USD 1.177 per 1K invoices
  bucket keys save USD 14.26/month of KMS requests
```

What the numbers say:

- **The required controls are cheap,** except residency. Keys, audit trails and data events cost under USD 50 a month together. Residency costs USD 382 because Global inference would be cheaper ([Chapter 29](29-cross-region-inference-and-region-economics.md)), and it ends only when Starter tenants sign the DPA that allows it.
- **Guardrails are the largest line,** USD 804 or 57 percent of security spend. They pass Formula 52.1 because a prompt-injection incident in invoice posting has a real price: a fraudulent payment, a reversal and a customer conversation [ILLUSTRATIVE USD 24,000 a year expected loss avoided].
- **Key rotation is easy to miss.** A KMS key is billed per key version, and its first two rotations each add one. A rotated key costs USD 3 a month from its second year onward. That is trivial for four keys and USD 1,245 a month for one key per tenant.
- **Per-tenant keys for everyone are rejected.** No tenant except CompanyB requires them, and access control already isolates tenants. CompanyB's key is absorbed: USD 36 a year is below any price worth quoting ([Chapter 50](50-chargeback-and-pricing-ai-features.md)).
- **Full extraction text logging is rejected for risk, not cost.** At USD 109 a month it is affordable. But it copies every invoice, which is personal and financial data, into a second store with a seven-year retention, and the invoice archive already keeps the source documents. The assistant's text is logged for 30 days only, for [Chapter 43](43-evaluation-economics.md)'s judge.
- **Scanning metadata with Comprehend is the wrong tool.** `DetectPiiEntities` bills at least 3 units per request, so scanning the attribution metadata of 1.41 million requests a month would cost USD 423. Validation at the gateway prevents the problem for nothing, and a 1 percent sample with the cheaper `ContainsPiiEntities` costs eight cents a month as a check.

All funded controls together cost USD 1,412 a month: USD 1.18 per thousand invoices, 7.6 percent of AI cost and about half a percent of COGS. Most of it is already inside earlier chapters' feature and platform costs. The new items (keys, data events, the sample scan and CompanyB's key) add about USD 20 a month to [Chapter 44](44-allocating-shared-platform-costs.md)'s platform pool.

## 52.4 Keep sensitive data out of attribution metadata

Attribution metadata travels further than application data, and to more readers.

| Metadata | Where it goes | Who can usually read it |
|---|---|---|
| cost allocation tags (resource, IAM principal, account) | CUR, Cost Explorer, Budgets, [Chapter 49](49-showback.md)'s dashboards | finance, FinOps, account teams, anyone with billing read |
| IAM principal ARN, including the role session name | CUR 2.0 `line_item_iam_principal` | the same |
| Bedrock `requestMetadata` | invocation logs | platform and FinOps |
| trace attributes | X-Ray, [Chapter 11](11-application-telemetry.md)'s telemetry | engineering |

Chapters 9 to 12 put tenant, feature and plan into all of these. Each is safe only if its values are opaque.

- **Use opaque identifiers:** `t-companyb`, not "CompanyB"; never an invoice number, a supplier name or a person's email. The mapping lives in the application database.
- **Keep emails out of role session names.** A session named after a user puts that email on every line item the session causes. Workload roles use the service name; people reach the AI account through Identity Center, whose user-level AI cost tracking is access-controlled by design.
- **Validate before attaching.** `metadata_guard.validate()` runs in the gateway. It enforces an allowlist of keys and a pattern for each value, and rejects anything with an @ or a run of 9 or more digits.

Query 52.1 audits what got through anyway. It scans the month's CUR tags and principals for:

- keys outside the allowlist;
- values containing @;
- values over 64 characters;
- values with 9 or more digits;
- session names with @.

## 52.5 The decision

The answer to the field decision: **a control is non-negotiable when a law, a contract or the audit scope requires it, and it is funded when it pays for itself in avoided loss. Both are funded as cost of goods, inside CPSO and the price floor, never as a discretionary line. Controls one tenant asks for are priced as add-ons when material and absorbed when not. Everything else is rejected, and its risk is prevented another way where one exists.**

CompanyASaaSProd's non-negotiables:

- one KMS key per data class with S3 Bucket Keys;
- invocation-log metadata for 90 days;
- CloudTrail data events on the invoice bucket;
- US-geography inference for tenants whose DPA requires it;
- no public network path to models.

Funded because they pay for themselves:

- guardrails;
- 30 days of assistant text for the judge;
- a 1 percent metadata PII sample.

## 52.6 Prove it in production

```sql
-- excerpt; full query in ch52-security-cost/sql/52-01-metadata-hygiene.sql
WITH kv AS (
  SELECT k, tags[k] AS v, line_item_iam_principal AS principal
  FROM ${cur_table} CROSS JOIN UNNEST(map_keys(tags)) AS t(k)
  WHERE billing_period = '${period}'
) ...
SELECT finding, item, line_items FROM findings ORDER BY line_items DESC, finding, item;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

Run it monthly. Any finding is a defect with an owner, and the fix is upstream: the tag policy, the gateway schema, or the role's session name. Hiding the column in a dashboard does not fix it. Tags already in past CUR files stay there, so check how long CUR data is retained and who can read it.

Re-price the control table each quarter from a new snapshot ([Chapter 6](06-pricing-data-you-can-reproduce.md)), and re-classify a control whenever a contract changes. When Starter tenants sign DPA v4, residency moves from required to optional, and [Chapter 29](29-cross-region-inference-and-region-economics.md)'s USD 382 becomes a saving.

## 52.7 Lab 52.1: Bucket Keys and scoped data events

### Prerequisites

- The invoice bucket `companyasaasprod-invoices-111122223333` and the data-class KMS key.
- An existing trail `companyasaasprod-audit`.
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch52-security-cost/iam-policy-lab-52-1.json`](../ch52-security-cost/iam-policy-lab-52-1.json) allows setting and reading the default encryption of the invoice bucket only, and setting and reading the event selectors of the one trail.

### Execution

```python
import boto3, lab_controls as lc
lc.bucket_key_encryption(boto3.client("s3"), "companyasaasprod-invoices-111122223333",
                         "arn:aws:kms:us-east-1:111122223333:key/1234abcd-12ab-34cd-56ef-1234567890ab")
print(lc.invoice_data_events(boto3.client("cloudtrail", region_name="us-east-1"), "companyasaasprod-audit",
                             "companyasaasprod-invoices-111122223333"))
```

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

`put_event_selectors` **replaces** the trail's selectors. The lab keeps management events in the first selector; if your trail records anything else, add it to the list first. A Bucket Key applies to objects written after it is enabled. Existing objects keep their per-object data keys until they are copied.

### Expected output [SIMULATED OUTPUT]

```
['management events', 'invoice object events']
```

### Cost exposure

Data events for the invoice bucket: about USD 4.80 a month at 4.8 million object operations. Bucket Keys reduce KMS request charges. Neither setting costs anything to configure.

### Cleanup

In production, keep both. In a test account, set the event selectors back to what `get_event_selectors` returned before the lab.

## 52.8 Verification checklist

- [ ] Every security and compliance control has a monthly cost and a class: required, justified, tenant ask or rejected.
- [ ] Required and justified controls are funded as COGS, inside CPSO and the price floor.
- [ ] KMS cost includes key versions from rotation; S3 Bucket Keys are on for high-volume buckets.
- [ ] Data events are scoped to the buckets that hold regulated data.
- [ ] Attribution metadata uses opaque identifiers, is validated at the gateway, and Query 52.1 finds nothing each month.
- [ ] The control table is re-priced quarterly and re-classified when contracts change.
