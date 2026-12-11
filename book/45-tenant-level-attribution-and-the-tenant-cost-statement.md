# Chapter 45. Tenant-Level Attribution and the Tenant Cost Statement

> **Field decision.** What level of tenant attribution accuracy do we commit to?

## 45.1 Why tenants, and why accuracy is a commitment

Chapters 12 and 44 attributed cost to features. CompanyASaaSProd sells to tenants, so the questions that set prices and margins are tenant questions:

- What does CompanyC cost us?
- Is the Starter plan profitable?
- Which tenant's growth will move the bill?

A tenant cost statement answers them each month, line by line, and reconciles to the AWS invoice.

Accuracy here is a commitment, not a hope. Once a statement goes to the account team, the finance team or a customer, someone will price a renewal from it ([Chapter 50](50-chargeback-and-pricing-ai-features.md)). An error of 20 percent in a tenant's cost becomes a 20 percent error in that tenant's margin. So the field decision asks what CompanyASaaSProd will promise, and what that promise costs to keep.

## 45.2 Formula 45.1: the reference attribution

The reference cost for each tenant follows each cost back to the activity that caused it:

| Line | Driver | Source |
|---|---|---|
| Extraction model | Tokens. These grow with pages: about 4,000 + 1,000 × pages per invoice, times the tenant's retry rate. | [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger |
| OCR | Pages | [Chapter 14](14-document-ingestion-and-processing.md) |
| GL classifier | Invoices | [Chapter 31](31-sagemaker-ai-inference-options.md) |
| Assistant | Questions | [Chapter 38](38-the-cost-anatomy-of-rag.md) |
| Agent | Exceptions × the tenant's category mix | [Chapter 41](41-the-cost-anatomy-of-agents.md) |
| Platform share | [Chapter 44](44-allocating-shared-platform-costs.md)'s activity allocation per feature, then the tenant's share of that feature's activity | [Chapter 44](44-allocating-shared-platform-costs.md) |

```bash
python3 ch45-tenant-attribution/tenant_attribution.py
```

```
Tenant cost, November 2026, reference attribution (Formula 45.1) [ILLUSTRATIVE profiles]

  line                t-companyb  t-companyc  t-companyd  t-longtail
  extraction model         5,916       3,134         457       2,893
  OCR                      1,171         790          74         502
  GL classifier               78          32           6          39
  assistant                   86         179          11          54
  agent                      644         398          88         497
  platform share             577         519          52         291
  total                    8,473       5,053         688       4,277
  per invoice            0.01412     0.02021     0.01376     0.01426
```

CompanyC costs USD 0.0202 per invoice. The other tenants cost USD 0.0138 to 0.0143, so CompanyC is 43 percent more than CompanyB. CompanyC's invoices average 3.4 pages, which means more OCR, more tokens and more retries. Its staff also ask more than half of all assistant questions.

## 45.3 Four levels of evidence

CompanyASaaSProd could produce a statement at four levels of evidence, each more expensive than the last:

- **L0.** The whole AI bill, split by invoice count. Free.
- **L1.** Tags only. CompanyB's application inference profile ([Chapter 4](04-the-running-workload-companyasaasprod.md)) makes CompanyB's extraction model cost exact; everything else is split by invoice count.
- **L2.** Each feature's cost split by its own outcome count: invoices, questions or exceptions.
- **L3.** The [Chapter 12](12-joining-telemetry-to-the-bill.md) request ledger for model cost, pages for OCR, sessions for the agent, and [Chapter 44](44-allocating-shared-platform-costs.md)'s drivers for the platform.

```
Attribution error by level of evidence (attributed vs reference):
  L0 AI bill by invoices               +9.1%      -23.8%      +12.0%       +8.1%   worst 23.8%
  L1 tags + invoices                   +5.8%      -21.4%      +15.5%      +11.4%   worst 21.4%
  L2 features by outcomes              +5.8%      -17.2%      +13.5%       +6.6%   worst 17.2%
  L3 request ledger + drivers          -0.2%       -0.2%       -0.2%       -0.2%   worst  0.2%

L3 operating cost $56.15/month; unattributed 0.2% = $36.98 reported as its own line
```

Three readings:

- **Every level below L3 under-charges CompanyC by 17 to 24 percent.** It is the tenant whose invoices are unusual. Counting outcomes cannot see what makes one outcome cost more than another. Under-charging CompanyC means over-charging the other three tenants, so even CompanyB, the best-measured tenant, is 6 percent off at L1 and L2.
- **Tagging the largest tenant is not enough.** L1 makes CompanyB's model line exact, but the rest of CompanyB's statement and all of the others still move with the invoice-count split. Errors in a tenant statement come from the lines that are *not* tagged.
- **L3 costs USD 56 a month.** That is the Athena ledger builds plus the invocation-log ingestion that [Chapter 44](44-allocating-shared-platform-costs.md) already counted in the platform pool. Its only error is the ledger's 0.2 percent unattributed residual, and that residual is not spread: it is shown. (L3 matches the reference here because the reference is built from the same drivers. In production, its error is bounded by the unattributed share and by how complete the drivers are, both of which Query 45.1 reports.)

## 45.4 The decision

The answer to the field decision is to **commit to L3 for every tenant**, with three numbers in writing:

1. **Every statement reconciles to the cent.** All tenants + unattributed + excluded credits = the AI account's CUR total for the month. A statement that does not reconcile is not published (Lab 45.1 enforces this).
2. **Unattributed stays at or below 1 percent of AI spend** ([Chapter 12](12-joining-telemetry-to-the-bill.md)'s threshold). It appears as its own line in the summary and is never spread into tenants' lines.
3. **Named tenants (Enterprise and Growth) are accurate to ± 2 percent; Starter tenants to ± 5 percent, committed in aggregate.** The 412 long-tail tenants get individual statements from the same ledger, but their accuracy is committed only for the tail as a whole. One unlogged call is a large share of a USD 5 statement.

L3 costs 0.3 percent of the AI bill to keep. The L2 error on CompanyC alone is USD 870 a month of misallocated cost, enough to mis-set CompanyC's renewal price ([Chapter 50](50-chargeback-and-pricing-ai-features.md)).

## 45.5 The statement

Query 45.1 produces the statement lines:

- **model**, by feature, from the [Chapter 12](12-joining-telemetry-to-the-bill.md) cost ledger;
- **usage**, by AWS product, split by tenant drivers (pages for Textract, invoices for SageMaker AI, sessions for AgentCore);
- **platform share**, split using Query 44.1's feature shares and each tenant's share of gateway requests within each feature.

Two rows are never spread:

- `unattributed` holds the ledger residual and any product that has no driver yet, such as `usage without drivers: AmazonSageMaker` until the GL classifier logs its tenant.
- `excluded: credits and refunds` is kept out of CPSO ([Chapter 5](05-how-aws-bills-ai.md)).

The test proves the invariant: all rows sum to the CUR total.

```sql
-- excerpt; full query in ch45-tenant-attribution/sql/45-01-tenant-statement.sql
SELECT tenant_id, line, ROUND(SUM(cost), 4) AS cost_usd
FROM (SELECT * FROM model UNION ALL SELECT * FROM other UNION ALL SELECT * FROM no_driver
      UNION ALL SELECT * FROM platform UNION ALL SELECT * FROM excluded) s
GROUP BY 1, 2 ORDER BY tenant_id, line;
```

Status: [TESTED-OFFLINE] on DuckDB with the [Chapter 12](12-joining-telemetry-to-the-bill.md) simulated month; [UNTESTED] on Athena.

The rendered statement for one tenant [SIMULATED OUTPUT]:

```
CompanyASaaSProd AI cost statement, t-companyc, 2026-11 (USD)
  model: assistant                                179.12
  model: extraction                             3,127.73
  platform share                                  518.96
  usage: AmazonBedrockAgentCore                   397.70
  usage: AmazonSageMaker                           32.11
  usage: AmazonTextract                           790.23
  total                                         5,045.85
  successful outcomes                          240,900
  cost per successful outcome                   0.02095
  reconciliation: all tenants + unattributed 36.98 + excluded = CUR 18,490.26 (difference +0.00)
```

The statement shows AWS cost only. Review minutes and rework ([Chapter 3](03-ai-unit-economics.md)) belong in *total* cost per outcome for design decisions. [Chapter 50](50-chargeback-and-pricing-ai-features.md) adds them for margin.

## 45.6 Lab 45.1: Publish reconciled tenant statements

### Prerequisites

- The [Chapter 12](12-joining-telemetry-to-the-bill.md) `cost_ledger` view.
- A `tenant_drivers` table (period, product, feature, tenant_id, amount) holding Textract pages, SageMaker AI invoices, AgentCore sessions and gateway requests per tenant.
- Query 44.1's output saved as `platform_alloc` (period, feature, share_of_pool).
- An Athena workgroup `finops` and Python 3.11+ with boto3.

### Least-privilege permissions

[`ch45-tenant-attribution/iam-policy-lab-45-1.json`](../ch45-tenant-attribution/iam-policy-lab-45-1.json) allows:

- Athena query actions on the `finops` workgroup;
- Glue catalog reads for the FinOps database;
- S3 reads of the CUR and FinOps buckets;
- writes of query results and statements;
- KMS use through S3 only.

### Execution

```python
import boto3, statement, sqltest
sql = sqltest.render("ch45-tenant-attribution/sql/45-01-tenant-statement.sql", cur_table="cur", period="2026-11",
                     tenant_drivers_table="tenant_drivers", platform_alloc_table="platform_alloc",
                     platform_products="'AmazonECS', 'AmazonCloudWatch'")
rows = statement.athena_rows(boto3.client("athena", region_name="us-east-1"), sql, "finops")
texts, diff = statement.render(rows, "2026-11", CUR_TOTAL, OUTCOMES_BY_TENANT)
statement.publish(boto3.client("s3"), "companyasaasprod-finops-111122223333", "2026-11", texts, diff)
```

`publish` refuses to write anything if the difference from CUR is a cent or more.

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

`texts` holds one statement per tenant, each shaped like the CompanyC statement in [Section 45.5](#455-the-statement), ending with a reconciliation line whose difference is `+0.00`. `publish` returns the S3 keys it wrote:

```
['tenant-statements/period=2026-11/t-companyb.txt', 'tenant-statements/period=2026-11/t-companyc.txt',
 'tenant-statements/period=2026-11/t-companyd.txt', 'tenant-statements/period=2026-11/t-longtail.txt']
```

If the difference is a cent or more, it raises `ValueError: statement does not reconcile to CUR` and writes nothing.

### Cost exposure

Athena at USD 5 per TB scanned. One month of the ledger and CUR for the AI account is a few GB, so the run costs under USD 0.05.

### Cleanup

None. Statements are records. Set an S3 lifecycle rule that matches your finance retention policy ([Chapter 52](52-security-and-compliance-costs.md)).

## 45.7 Verification checklist

- [ ] Every tenant statement reconciles to the AI account's CUR total, with unattributed and excluded rows shown.
- [ ] Unattributed is at or below the committed threshold, and each cause over USD 10 is named.
- [ ] Each line has a named driver that reflects cost, not just outcome count, for tenants whose outcomes differ.
- [ ] The committed accuracy is written per tenant class and reviewed when a tenant's profile changes.
- [ ] No statement is published before the month's CUR is final, and restatements are versioned.
