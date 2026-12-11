# Chapter 44. Allocating Shared Platform Costs

> **Field decision.** Which allocation method is fair, explainable, and cheap to compute?

## 44.1 The pool nobody owns

Chapters 24 to 43 made the direct costs of CompanyASaaSProd's three AI features attributable: tokens, runtimes, vector stores and OCR. What is left is the **shared platform pool**, the things all three features use together:

- the AI gateway that every model call passes through ([Chapter 4](04-the-running-workload-companyasaasprod.md));
- the invocation logs, metrics and alarms that make attribution possible (Chapters 9 to 11);
- the idle share of the shared GPU nodes, which [Chapter 13](13-cost-categories-and-split-cost-allocation.md) sent to the platform rather than to the features;
- evaluation ([Chapter 43](43-evaluation-economics.md));
- the cost ledger itself ([Chapter 12](12-joining-telemetry-to-the-bill.md)).

[Chapter 3](03-ai-unit-economics.md) put a placeholder of USD 0.004 per invoice on this pool. [Chapter 5](05-how-aws-bills-ai.md) put USD 620 on the gateway. [Chapter 13](13-cost-categories-and-split-cost-allocation.md) split the pool in proportion to each feature's spend, and said this chapter would replace that.

## 44.2 What is in the pool

The script prices the November pool from the `batch7` snapshot ([`common/pricing/batch7-us-east-1-2026-12-10.json`](../common/pricing/batch7-us-east-1-2026-12-10.json)) [prices MEASURED, us-east-1, 2026-12-10; resource counts and volumes ILLUSTRATIVE]:

```bash
python3 ch44-shared-allocation/allocation.py
```

```
CompanyASaaSProd shared platform pool, November 2026
  evaluation                   $  534.00   driver: evaluation_usd
  GPU idle capacity            $  299.00   driver: gpu_requested_hours
  interface endpoints          $  175.68   driver: gateway_gb
  metrics and alarms           $  132.00   driver: metrics
  gateway compute (Fargate)    $  115.34   driver: gateway_requests
  NAT gateways                 $   98.98   driver: erp_gb
  logs (ingest + storage)      $   31.15   driver: log_gb
  load balancer                $   28.11   driver: gateway_requests
  cost ledger                  $   25.00   driver: gateway_requests
  total                        $1,439.26
```

The components and the prices behind them:

| Component | Resources | Prices |
|---|---|---|
| Gateway | 4 Fargate tasks (1 vCPU, 2 GB, Arm), always on | USD 0.03238 per vCPU-hour, USD 0.00356 per GB-hour |
| Load balancer | 1 Application Load Balancer | USD 0.0225 per hour, USD 0.008 per LCU-hour |
| Interface endpoints | 8 AWS services × 3 Availability Zones | USD 0.01 per endpoint-hour, USD 0.01 per GB |
| NAT gateways | 3, for ERP APIs on the internet | USD 0.045 per hour, USD 0.045 per GB |
| Logs | Invocation logs, 3 months' retention | USD 0.50 per GB ingested, USD 0.03 per GB-month |
| Metrics and alarms | Custom metrics and alarms | USD 0.30 per metric-month, USD 0.10 per alarm |

[Chapter 5](05-how-aws-bills-ai.md)'s USD 620 gateway placeholder becomes USD 418: Fargate, the load balancer, the endpoints and NAT.

## 44.3 Four methods

**Proportional** splits the pool by each feature's direct spend. **Equal** splits it evenly. **Two-part** splits 20 percent evenly, as a readiness charge, and 80 percent by gateway requests. **Activity-based** (Formula 44.1) allocates each component by the driver that causes it:

```
alloc(feature) = Σ over components c of  cost(c) × driver_c(feature) / Σ driver_c(all features)
```

The drivers are as follows:

| Component | Driver |
|---|---|
| Gateway, load balancer, ledger | Requests |
| Interface endpoints | Bytes to AWS services |
| NAT gateways | Bytes to ERP APIs |
| Logs | Log bytes |
| Metrics and alarms | Metric count |
| GPU idle capacity | Requested GPU-hours |
| Evaluation | The evaluation cost each feature's quality checks caused, already tagged in [Chapter 43](43-evaluation-economics.md) |

```
  method         extraction   assistant       agent  worst dev  drivers  $/month to compute
  proportional        1,274          28         137      102%        1    0.00
  equal                 480         480         480       24%        0    0.00
  two-part              955         294         191       52%        1    0.50
  activity              629         412         398        0%        7    2.00
```

"Worst dev" is the largest error for any feature, measured against the activity method. The activity method is taken as the reference because it is the only one in which a feature's share changes when, and only when, its use of the platform changes.

Three findings:

- **Proportional is the worst method here, not a safe default.** It charges extraction USD 1,274, twice its activity share, because extraction has 88 percent of the direct spend. It charges the assistant USD 28, a fifteenth of its share. After Chapters 39 and 40 made the assistant cheap, it still causes almost half of the evaluation spend and a fifth of the metrics. Under proportional allocation, a feature that cuts its direct cost also escapes its platform cost. That rewards the wrong thing.
- **Request-weighted methods over-charge high-volume, low-touch features.** Extraction makes 75 percent of gateway requests, but it causes little of the evaluation, GPU idle or metrics cost. The two-part method misses by 52 percent.
- **Equal happens to be close, by coincidence.** The three features use the platform in roughly equal measure this month. That will not hold when the agent's traffic grows. A method that is right only by coincidence cannot be defended to a feature owner.

## 44.4 Formula 44.2: NAT or interface endpoint

[Chapter 5](05-how-aws-bills-ai.md) promised a NAT-versus-endpoint comparison. For one AWS service reached from private subnets where NAT gateways already exist:

```
NAT       = GB × USD 0.045
endpoint  = AZs × 730 h × USD 0.01  +  GB × USD 0.01
break-even GB = AZs × 730 × 0.01 / (0.045 − 0.01) = 626 GB a month (3 AZs)
```

```
Formula 44.2, Bedrock traffic 48.2 GB/month: NAT $2.17 vs endpoint $22.38; endpoint pays above 626 GB/month per service
```

Text is small. CompanyASaaSProd's 2.1 million gateway requests a month move 48 GB, so an interface endpoint for `bedrock-runtime` costs 10 times what NAT would. CompanyASaaSProd keeps the endpoints anyway, for a reason that is not cost: endpoint policies restrict which models and accounts the gateway can reach ([Chapter 51](51-finops-governance-for-ai.md)), and the traffic never leaves the AWS network ([Chapter 52](52-security-and-compliance-costs.md)). Record the USD 20 a month next to that security decision. The arithmetic turns the other way for services that move documents: an endpoint for S3 is a free gateway endpoint, and anything that sends page images to a model passes 626 GB quickly.

## 44.5 The decision

CompanyASaaSProd adopts **activity-based allocation with seven drivers**. All of the drivers already exist:

- gateway logs for requests and bytes;
- the [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger for log bytes;
- split cost allocation data for GPU hours;
- the `feature=evaluation` tag for evaluation.

Computing it costs about USD 2 a month in Athena scans. The answer to the field decision: **fair means a feature's share moves only with its own use; explainable means every driver can be read off a log the feature owner can see; cheap means it reuses data you already collect.** Activity-based allocation meets all three. Proportional allocation fails the first.

The placeholders change as follows:

| Placeholder | Was | Now |
|---|---|---|
| Platform share per invoice ([Chapter 3](03-ai-unit-economics.md)) | USD 0.004 | **USD 0.00052** |
| Platform share per answered question | | USD 0.0027 |
| Platform share per exception | | USD 0.0074 |

[Chapter 3](03-ai-unit-economics.md)'s placeholder was 8 times too high: it assumed a platform as large as extraction's OCR bill. With the measured figure, extraction's CPSO falls by USD 0.0035 per invoice. That is about USD 4,200 a month that had been charged to extraction for a platform it does not use.

Two rules come with the method:

1. **Unattributed cost stays out.** The pool contains only resources tagged `pool=shared-platform`. The ledger's unattributed residual ([Chapter 12](12-joining-telemetry-to-the-bill.md)) is reported as its own line and is never spread through the pool ([Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md)).
2. **Drivers are versioned with the month.** Query 44.1 reads the drivers table by period, so a past month can be re-run and gives the same answer.

## 44.6 Lab 44.1: Measure drivers and allocate in Athena

### Prerequisites

- Gateway access logs in CloudWatch Logs, with `feature`, `request_bytes` and `response_bytes` fields ([Chapter 11](11-application-telemetry.md)).
- Shared resources tagged `pool=shared-platform`, with the tag activated as a cost allocation tag.
- An S3 bucket for drivers, catalogued as `drivers` in Athena (period, driver, feature, amount).
- Python 3.11+ and boto3.

### Least-privilege permissions

[`ch44-shared-allocation/iam-policy-lab-44-1.json`](../ch44-shared-allocation/iam-policy-lab-44-1.json) allows:

- `logs:StartQuery` on the gateway log group;
- `logs:GetQueryResults` on the same log group;
- `s3:PutObject` under `allocation-drivers/`;
- `kms:GenerateDataKey` through S3 only.

### Execution

```python
import boto3, drivers
logs = boto3.client("logs", region_name="us-east-1")
d = drivers.gateway_drivers(logs, "/companyasaasprod/ai-gateway", START_EPOCH, END_EPOCH)
d.update(OTHER_DRIVERS)          # log_gb, metrics, gpu_requested_hours, evaluation_usd, erp_gb
drivers.upload(boto3.client("s3"), "companyasaasprod-finops-111122223333", "2026-11", d)
```

Then run [`sql/44-01-activity-allocation.sql`](../ch44-shared-allocation/sql/44-01-activity-allocation.sql) in Athena with `cur_table`, `drivers_table` and `period` set.

Status: [`allocation.py`](../ch44-shared-allocation/allocation.py), [`drivers.py`](../ch44-shared-allocation/drivers.py) and Query 44.1 [TESTED-OFFLINE] (botocore Stubber, DuckDB); [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
feature     allocated_usd  share_of_pool
extraction         629.12         0.4371
assistant          412.20         0.2864
agent              397.94         0.2765
```

### Cost exposure

The Logs Insights query is billed at USD 0.005 per GB scanned. A month of gateway logs (about 2 GB without bodies) costs about a cent. The Athena query scans one month of CUR rows tagged `shared-platform`, which comes to well under a cent.

### Cleanup

Keep the drivers. They are the audit trail for every allocated number.

## 44.7 Verification checklist

- [ ] The shared platform pool is defined by a tag, and its total reconciles to CUR.
- [ ] Each pool component has one named driver that its consumers can see.
- [ ] A feature that reduces its own use of a component sees its allocation fall; one that only reduces its direct spend does not.
- [ ] Drivers are stored per period, so past allocations can be reproduced.
- [ ] Unattributed cost is excluded from the pool and reported separately.
- [ ] Network paths (NAT, endpoints) were chosen with Formula 44.2, and any security premium is recorded.
