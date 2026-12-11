# Chapter 15. Storage Tiers and Lifecycle for AI Data

> **Field decision.** What is our retention schedule for raw documents, intermediate results, invocation logs, and vectors, and which storage class does each spend its life in?

## 15.1 AI workloads hoard

An AI pipeline produces more data than it consumes. For every CompanyASaaSProd invoice, S3 holds the original PDF, Textract's output, the extraction result, and an invocation log record. With text delivery on, that log record contains the full prompt and completion. Nobody decided to keep all of it forever. Nobody decided to delete it either, so the default wins, and the default is S3 Standard with no expiry.

Storage is rarely the largest line in an AI bill. At CompanyASaaSProd it is under 1 percent. But it is the line that only grows, and the line that holds customer data you may not be allowed to keep. The retention schedule is a cost decision, a security decision, and a compliance decision, and all three point the same way: keep what you need, in the cheapest class that meets its access pattern, for exactly as long as you must.

## 15.2 CompanyASaaSProd's data inventory

| Dataset | Per month [ILLUSTRATIVE] | Object size | Who reads it, when | Required retention |
|---|---|---|---|---|
| Raw invoices (PDF) | 1.2 M objects, 286 GB | 250 KB | Exceptions and disputes in the first 30 days; audits rarely after (0.1 percent of a month's invoices per month) | 7 years, by tenant contract |
| OCR output (JSON) | 1.2 M objects, 69 GB | 60 KB | The extraction retry and the 30-day content-hash cache ([Chapter 14](14-document-ingestion-and-processing.md)) | 30 days. It can be regenerated for USD 0.002 per invoice. |
| Invocation logs with bodies | 260 k objects, 43 GB | 175 KB | The [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger; incident debugging | 90 days. They contain invoice text. |
| Invocation metadata (Parquet) | 720 objects, 3 GB | 4 MB | The monthly ledger and year-over-year comparison | 13 months |
| Extraction results | In the application database | | | Life of the contract |
| Vectors | In the vector store ([Chapter 39](39-vector-store-economics.md)) | | | Until the source document is deleted |

The derived datasets matter as much as the raw one. OCR output is cheaper to regenerate than to keep. Invocation log bodies are a liability after the incident window: they hold the same customer data as the invoices, without the invoice bucket's access controls. [Chapter 12](12-joining-telemetry-to-the-bill.md)'s ledger needs only the metadata, so a nightly job writes the metadata columns to Parquet and the bodies expire.

## 15.3 What each class really costs

Prices per GB-month in us-east-1 (Price List AmazonS3 offer 20261210021106; AmazonS3GlacierDeepArchive offer 20261209191954) [MEASURED]:

| Class | Storage | Per-object request to move in | Retrieval | Minimum duration |
|---|---|---|---|---|
| S3 Standard | USD 0.023 (first 50 TB) | | | |
| S3 Standard-IA | USD 0.0125 | USD 0.01 per 1,000 | USD 0.01 per GB | 30 days |
| S3 Glacier Instant Retrieval | USD 0.004 | USD 0.02 per 1,000 | USD 0.03 per GB | 90 days |
| S3 Glacier Deep Archive | USD 0.00099 | USD 0.05 per 1,000 | USD 0.0025 per GB (bulk), USD 0.02 (standard) | 180 days |
| S3 Intelligent-Tiering | USD 0.023 / 0.0125 / 0.004 (frequent / infrequent / archive instant) | Monitoring USD 0.0025 per 1,000 objects per month | None | |

Glacier Deep Archive also adds 40 KB per object: 8 KB billed at S3 Standard rates and 32 KB at Deep Archive rates. Since September 2024, lifecycle rules by default do not transition objects smaller than 128 KB, because "the transition costs can outweigh the storage savings" (Amazon S3 User Guide, "Transitioning objects using Amazon S3 Lifecycle").

The per-object charges are what make AI data different. Invoices, OCR pages, and log batches are small objects in large numbers. For a 250 KB invoice:

```
(15.1) payback of a transition (months) = per-object transition fee / per-object monthly saving
  Standard → Standard-IA:            0.00001  / (250 KB × (0.023 − 0.0125)/GB)             ≈  4.0 months
  Standard → Glacier IR:             0.00002  / (250 KB × (0.023 − 0.004)/GB)              ≈  4.4 months
  Glacier IR → Deep Archive:         0.00005  / (250 KB × (0.004 − 0.00099)/GB − overhead) ≈ 98 months
(15.2) Intelligent-Tiering monitoring per object-month  USD 0.0000025
       infrequent-tier saving per 250 KB object-month   USD 0.0000025   (break-even)
```

Moving a 250 KB invoice from Glacier Instant Retrieval to Deep Archive takes 98 months to pay back, longer than the six years left in its retention period. At 1 MB the payback is 18 months, and at 10 MB under two. Intelligent-Tiering's monitoring fee equals the whole infrequent-tier saving for a 250 KB object, so it pays only once objects reach the archive-instant tier. **For small objects, count the objects before you count the gigabytes.**

## 15.4 Worked example: five policies over seven years

[`ch15-storage/lifecycle_cost.py`](../ch15-storage/lifecycle_cost.py) simulates 84 monthly cohorts of every dataset under five policies [ILLUSTRATIVE volumes, MEASURED prices]:

```
policy                              month 12  month 84  7-year total
P0 keep everything in Standard           111       775        32,918
P1 lifecycle schedule                     65       163        11,006   (transitions 7,261)
P2 Intelligent-Tiering for raw            65       363        16,063   (monitoring 10,710)
P3 one transition: Glacier IR             48       131         6,972   (transitions 1,993)
P4 bundles to Deep Archive                19        72         3,458   (retrieval 1,505)
```

- **P0** is the default. Its cost is not large: USD 775 a month by year seven. The problem is that it keeps invoice text in log bodies forever.
- **P1** is the textbook schedule: Standard-IA at 30 days, Glacier IR at 90, Deep Archive at a year, expiry at seven years, plus the retention rules for derived data. Two-thirds of its cost is transition requests.
- **P2** puts raw invoices in Intelligent-Tiering. Monitoring 1.2 million new objects a month costs more than the storage it saves.
- **P3** makes one transition, to Glacier Instant Retrieval at 30 days, and keeps millisecond access for audits and disputes. It costs 37 percent less than P1.
- **P4** writes daily per-tenant bundles of about 1,000 invoices and archives the bundles to Deep Archive. It is the cheapest. But reading one invoice means restoring its 250 MB bundle and waiting up to 12 hours (48 for bulk), and the bundling job is code you must run and test.

**CompanyASaaSProd's decision is P3.** It saves USD 25,900 over seven years against the default and USD 4,000 against the textbook schedule. P4's further USD 3,500 over seven years does not buy back an audit response time measured in days. The decision would change at a different object size: CompanyC's scanned medical-supply invoices average 1.8 MB, and for those, a Deep Archive transition after a year pays back within the retention period.

The retention rules for derived data are the same in P1 to P4, and they matter more than the storage class. Expiring OCR output after 30 days and log bodies after 90 days removes 1.3 TB of invoice text a year from places that were never meant to hold it.

## 15.5 Lab 15.1: Apply the retention schedule

**Status:** [`lifecycle_cost.py`](../ch15-storage/lifecycle_cost.py), [`bucket_inventory.py`](../ch15-storage/bucket_inventory.py) [TESTED-OFFLINE] (5 tests, botocore Stubber for CloudWatch). [`companyasaasprod-data-lifecycle.yaml`](../ch15-storage/companyasaasprod-data-lifecycle.yaml) and the updated Lab 4.1 template pass cfn-lint; deployment [UNTESTED].

### Prerequisites

- Lab 4.1 stack (`companyasaasprod-attribution-foundation`) deployed. Its template now has a `RawInvocationLogS3ExpirationDays` parameter, default 400 days, the retention [Chapter 4](04-the-running-workload-companyasaasprod.md) set. It also has a `metadata-parquet/` rule.
- The AI account, us-east-1.

### Least-privilege permissions

[`ch15-storage/iam-policy-lab-15-1.json`](../ch15-storage/iam-policy-lab-15-1.json): `cloudwatch:GetMetricData`; S3 bucket creation and lifecycle, tagging, encryption, public-access-block, and versioning actions on `companyasaasprod-*` buckets only; CloudFormation on the two stacks only.

### Execution

```bash
cd ch15-storage
python3 -m pytest -q
python3 lifecycle_cost.py                                   # Section 15.4 table
python3 bucket_inventory.py companyasaasprod-bedrock-invocation-logs-<account>-us-east-1 # before
aws cloudformation deploy --stack-name companyasaasprod-data-lifecycle --region us-east-1 \
  --template-file companyasaasprod-data-lifecycle.yaml --parameter-overrides Suffix=<account-id>
aws cloudformation deploy --stack-name companyasaasprod-attribution-foundation --region us-east-1 \
  --template-file ../ch04-companyasaasprod/companyasaasprod-attribution-foundation.yaml \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides RawInvocationLogS3ExpirationDays=90 GatewayPrincipalArn=<unchanged>
aws s3api get-bucket-lifecycle-configuration --bucket companyasaasprod-raw-documents-<account-id>
```

### Expected output [SIMULATED OUTPUT]

```
companyasaasprod-bedrock-invocation-logs-222233334444-us-east-1: 1,040,000 objects, avg 175 KB, ~USD 3.98/month storage
   StandardStorage                         173.2 GB   USD       3.98
```

After deployment, `get-bucket-lifecycle-configuration` lists the three rules on the raw-documents bucket. Lifecycle rules run asynchronously, and the first expirations appear within about two days.

### Cost exposure

Creating buckets and rules: no charge. [`bucket_inventory.py`](../ch15-storage/bucket_inventory.py): 8 metrics per bucket, USD 0.00008 per run. **Expiration is irreversible.** Before you lower `RawInvocationLogS3ExpirationDays`, confirm that the [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger reads Parquet metadata, not raw logs, for months older than 90 days.

### Cleanup

The raw-documents bucket has `DeletionPolicy: Retain`. To remove a test deployment, empty the bucket, delete the stack, and then delete the bucket. To restore [Chapter 4](04-the-running-workload-companyasaasprod.md)'s log retention, redeploy Lab 4.1 with `RawInvocationLogS3ExpirationDays=400`.

## 15.6 Verification checklist

- [ ] Every AI dataset has an owner, an access pattern, a retention period, and a storage class schedule, written down.
- [ ] Derived data (OCR output, caches, log bodies) expires on a schedule shorter than the raw data it came from.
- [ ] Transitions are chosen with Formula 15.1 at your real object size, not by habit.
- [ ] Intelligent-Tiering is used only where objects are large or access is truly unknown.
- [ ] Buckets with an average object under 128 KB have no transition rules ([`bucket_inventory.py`](../ch15-storage/bucket_inventory.py) flags them).
- [ ] Versioned buckets expire noncurrent versions, and every bucket aborts incomplete multipart uploads.
- [ ] Customer content in logs has a retention shorter than or equal to the content it came from.
