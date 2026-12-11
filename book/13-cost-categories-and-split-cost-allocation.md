# Chapter 13. Cost Categories and Split Cost Allocation Data

> **Field decision.** Which shared costs can AWS split for us, and which must we split ourselves?

## 13.1 Three kinds of shared cost

After Chapters 9 to 12, most of CompanyASaaSProd's AI cost has an owner. Three kinds of cost still do not:

1. **Cost that needs a business mapping, not a tag.** Examples are Textract usage in the application account, an untagged S3 bucket, and enterprise support. The resource cannot carry the answer, but a rule can.
2. **Shared compute.** One GPU node runs pods for three features. The instance has one resource ID and one bill line.
3. **Shared platform.** The AI gateway, observability, and networking serve every feature and tenant.

AWS offers a tool for each, and each has a limit that decides how far you can rely on it:

| AWS capability | What it splits | Where the result appears | What it cannot do |
|---|---|---|---|
| **Cost Categories rules** (regular and inherited-value) | Maps line items to business values by account, service, usage type, tag, or another category | CUR 2.0 `cost_category` column, Cost Explorer, AWS Budgets | Divide one line item between several values |
| **Cost Categories split charge rules** | Divides one category value's cost across others: proportional, fixed percentages, or even | **Only the Cost Categories details page** and its CSV download | Appear in CUR, Cost Explorer, or Budgets |
| **Split cost allocation data** | Divides EC2 instance cost across ECS tasks and EKS pods by CPU, memory, and (EKS) accelerators | **Only CUR and CUR 2.0** (`split_line_item_*` columns and new usage records) | Appear in Cost Explorer; split anything that is not a container on EC2 |

The second row surprises most teams. The AWS Billing User Guide is explicit: split charge rules and their allocated costs "do not appear and don't impact your AWS Cost and Usage Reports, Cost Explorer, and other AWS Cost Management tools." Use split charge rules for a quick management view. If the allocation must flow into a tenant statement or a chargeback, compute it yourself (Query 13.3, and [Chapter 44](44-allocating-shared-platform-costs.md) for driver-based allocation).

## 13.2 Cost Categories for business mappings

A cost category is an ordered list of rules. Rules are evaluated top-down, and the first match wins. Cost that matches no rule gets the default value. Two rule types exist (Cost Explorer API, `CostCategoryRuleType`):

- **REGULAR**: an expression over dimensions (`LINKED_ACCOUNT`, `SERVICE_CODE`, `USAGE_TYPE`, and others), tags, or other cost categories, combined with `And`, `Or`, `Not`.
- **INHERITED_VALUE**: the value is taken from a tag key or the linked account name. One rule turns a `feature` tag into a `feature` category, with no list to maintain.

CompanyASaaSProd defines two categories in [`ch13-cost-categories/cost-categories.yaml`](../ch13-cost-categories/cost-categories.yaml):

**`companyasaasprod-cost-pool`** maps every line item to [Chapter 4](04-the-running-workload-companyasaasprod.md)'s pools. Shared cost comes first, so that a tagged gateway is never captured by a service rule further down:

```
1 shared-platform   tag cost-pool = shared-platform
2 direct-compute    tag cost-pool = direct-compute  OR  service AmazonSageMaker
3 direct-model      service in AmazonBedrock, AmazonBedrockService, AmazonBedrockFoundationModels
4 data              tag cost-pool = data  OR  service in AmazonTextract, AmazonS3
  default           unallocated
```

**`companyasaasprod-feature`** inherits the `feature` tag and adds one backstop: Textract in the application account maps to `extraction` ([Chapter 9](09-tagging-strategy.md)'s gap).

The categories cost nothing, and they give every AWS cost tool a business view. Two cautions:

- Rules see cost allocation tags only after activation ([Chapter 9](09-tagging-strategy.md)), and inherited-value categories must reach the **Applied** status before split charge rules can use their values.
- The bill's `costCategory` values describe *where cost belongs by rule*, not *who consumed it*. Cost Categories cannot split a Bedrock line between tenants. That is [Chapter 12](12-joining-telemetry-to-the-bill.md)'s ledger.

## 13.3 Split charge rules, and why CompanyASaaSProd recomputes them

CompanyASaaSProd's template also defines a split charge rule: source `shared-platform`, targets `direct-model`, `direct-compute`, `data`, method `PROPORTIONAL`. "Proportional" means each target receives a share equal to its part of the targets' combined cost (AWS Billing User Guide, "Splitting charges within cost categories"). A value can be a source only once, cannot be both source and target, and a category can have up to 10 split charge rules.

Because the result only appears on one console page, Query 13.3 reproduces it from CUR 2.0's `cost_category` column. On CompanyASaaSProd's simulated November [SIMULATED OUTPUT, scale 0.01, ×100 to full volume]:

```
pool             cost_before_split  cost_after_split
direct-model             13,893            14,174
data                     12,000            12,243
direct-compute            4,936             5,036
shared-platform             624                 0
```

The total is unchanged. Proportional splitting is the right default for a small shared pool. It is the wrong one for a large pool, because it charges features by their spend rather than by their use of the shared thing. [Chapter 44](44-allocating-shared-platform-costs.md) replaces it with usage drivers: gateway requests, log bytes, and vector store queries.

## 13.4 Split cost allocation data for shared GPU nodes

Split cost allocation data creates container-level usage records in CUR for Amazon ECS tasks and Amazon EKS pods, based on "the amortized cost of the instance and the percentage of CPU and memory resources consumed by the containers." For Amazon EKS on accelerated instances (NVIDIA and AMD GPUs, AWS Trainium, AWS Inferentia, since September 2025), it also allocates the accelerators (AWS Data Exports User Guide, "Understanding split cost allocation data," retrieved 2026-12-10).

**The algorithm,** from the guide's accelerated-instance example and implemented in [`split_cost_model.py`](../ch13-cost-categories/split_cost_model.py):

```
(13.1) unit weights        GPU 9;  vCPU 0.9;  GiB memory 0.1     (no accelerator: vCPU 9, GiB 1)
(13.2) rate_r              = instance_hourly_cost × w_r / Σ_r (w_r × capacity_r)
(13.3) allocated_r,pod     = requested_r          (accelerated instances: "Resource requests" only)
                           = max(requested_r, used_r)  (Prometheus or Container Insights option)
(13.4) split_cost_pod      = Σ_r allocated_r,pod × rate_r
(13.5) unused_r            = max(capacity_r − Σ_pods allocated_r, 0)
(13.6) unused_cost_pod     = Σ_r unused_r × rate_r × allocated_r,pod / Σ_pods allocated_r
```

Our implementation reproduces the guide's per-GPU and per-vCPU rates for its p3.16xlarge example: USD 0.504 and USD 0.050 per hour. The guide prints USD 0.00506 per GB-hour for memory. Only USD 0.00561 makes the three rates add up to the example's USD 10 instance cost, so we treat the printed value as a typo. Check the model against your own CUR before you rely on it for forecasts.

Three operational facts from the guide's "Enabling split cost allocation data" page:

- Opt in from the management (payer) account, under **Cost Management preferences**, then include split cost allocation data in the export ([Chapter 7](07-cur2-data-exports-athena.md)'s export already does: `INCLUDE_SPLIT_COST_ALLOCATION_DATA = TRUE`). Data can take up to 24 hours to appear.
- It is "not available in Cost Explorer."
- For accelerated instances, only the **Resource requests** option is supported. A pod's GPU, CPU, and memory requests decide its share. Over-requesting a GPU is charged to the team that over-requested.

EKS split rows carry `aws:eks:cluster-name`, `aws:eks:namespace`, `aws:eks:node`, `aws:eks:workload-name`, `aws:eks:workload-type`, and `aws:eks:deployment` as cost allocation tags, enabled by default. Since October 2025 you can also import up to 50 Kubernetes custom labels per pod as cost allocation tags. CompanyASaaSProd labels pods with `feature` and `cost-pool`, so CUR can carry the feature directly instead of through the namespace mapping in Query 13.1.

**Split rows are extra rows.** The parent instance's line item still carries the instance cost. Sum `split_line_item_split_cost + split_line_item_unused_cost` for container views. Exclude rows with a `split_line_item_parent_resource_id` from bill totals, as Query 13.3 does, or you will count the node twice. Query 13.2 checks that the split rows of each node add up to the node.

## 13.5 Worked example: CompanyASaaSProd's ML node

CompanyASaaSProd runs one Amazon EKS node, a g6.12xlarge (4 NVIDIA L4 GPUs, 48 vCPU, 192 GiB), at USD 4.6016 per hour On-Demand in us-east-1 (Price List AmazonEC2 offer 20261209231659, `BoxUsage:g6.12xlarge`) [MEASURED]. Its pods [ILLUSTRATIVE]:

| Pod | Namespace | GPU / vCPU / GiB requested | Runs |
|---|---|---|---|
| `doc-layout` | ingest (extraction) | 2 / 16 / 64 | Always |
| `reranker` | assistant | 1 / 8 / 32 | Always |
| `eval-batch` | eval | 1 / 8 / 32 | 6 hours a day |
| `system-daemons` | kube-system | 0 / 2 / 4 | Always |

Equation 13.2 gives USD 0.4209 per GPU-hour, USD 0.04209 per vCPU-hour, and USD 0.004676 per GiB-hour. When the evaluation job is not running (18 hours a day), one GPU, 22 vCPUs, and 92 GiB sit idle. Equation 13.6 spreads that idle cost over the GPU-holding pods.

Query 13.1 on the simulated month [SIMULATED OUTPUT, ×100 to full volume]:

```
namespace    feature          split_cost  unused_cost  total_cost  unused_share
ingest       extraction            1,306          682       1,989         0.343
assistant    assistant               653          341         994         0.343
eval         evaluation              163           37         201         0.186
kube-system  shared-platform          74           56         130         0.428
```

A third of the extraction and assistant cost is idle capacity they did not ask for. It lands on them because they happened to share a node with a part-time job. If you charge them `total_cost`, they cannot reduce their bill by using less. Their requests already match their use, and the idle GPU belongs to the evaluation team's schedule.

**CompanyASaaSProd's decision:**

- Features are charged `split_cost`: their requests at the node's unit rates. Over-requesting still costs the team that does it.
- `unused_cost` goes to the platform's `shared-platform` pool as **idle capacity**. It is reported every week as a percentage of the node, with an owner (the ML platform team), and allocated by [Chapter 44](44-allocating-shared-platform-costs.md)'s drivers only at month end.
- An idle share above 25 percent for two weeks triggers right-sizing. [Chapter 34](34-right-sizing-accelerated-instances.md) does this for CompanyASaaSProd: it moves `eval-batch` to its own g6.xlarge that runs only during the job.

That split is the general answer to the chapter's question. **Let AWS split what it measures** (containers on EC2, in CUR). **Map with Cost Categories what a rule can decide** (ownership of untaggable cost). **Split yourself whatever depends on your own demand signal** (tenants, idle capacity policy, shared platform drivers), in the ledger, where the rule is visible and versioned.

## 13.6 Lab 13.1: Cost categories as code

**Status:** [`cost-categories.yaml`](../ch13-cost-categories/cost-categories.yaml) [TESTED-OFFLINE] with cfn-lint, and its rules are evaluated against simulated CUR rows by [`ch13_data.py`](../ch13-cost-categories/ch13_data.py). Deployment [UNTESTED]. Queries 13.1 to 13.3 and [`split_cost_model.py`](../ch13-cost-categories/split_cost_model.py) [TESTED-OFFLINE] (8 tests).

### Prerequisites

- Management account access, us-east-1 (Cost Categories are global; the stack lives in us-east-1).
- Cost allocation tag `cost-pool` and `feature` activated (Lab 9.1).
- [Chapter 7](07-cur2-data-exports-athena.md) CUR 2.0 table, for Queries 13.1 to 13.3.

### Least-privilege permissions

[`ch13-cost-categories/iam-policy-lab-13-1.json`](../ch13-cost-categories/iam-policy-lab-13-1.json): the Cost Categories definition actions (`ce:CreateCostCategoryDefinition`, `UpdateCostCategoryDefinition`, `DeleteCostCategoryDefinition`, `DescribeCostCategoryDefinition`, `ListCostCategoryDefinitions`, `TagResource`, `ListTagsForResource`) and `ce:GetCostAndUsage`, plus CloudFormation on the `companyasaasprod-cost-categories` stack only. The create and list actions do not support resource-level permissions, so they, and `ce:GetCostAndUsage`, use `"Resource": "*"`; the update, delete, describe and tag actions are scoped to `costcategory/*` in the account ([Appendix A](56-appendix-a-iam-policy-reference.md)). Restrict it with a permissions boundary or an SCP that limits Cost Management changes to the FinOps role.

### Execution

```bash
cd ch13-cost-categories
python3 -m pytest -q                     # offline: rules, split model, Queries 13.1 to 13.3
python3 split_cost_model.py              # per-hour pod split for the g6.12xlarge node
python3 ch13_offline.py                  # Queries 13.1 to 13.3 on simulated data
aws cloudformation deploy --stack-name companyasaasprod-cost-categories \
  --template-file cost-categories.yaml --region us-east-1 \
  --parameter-overrides AppAccountId=111122223333
aws ce get-cost-and-usage --time-period Start=2026-11-01,End=2026-12-01 --granularity MONTHLY \
  --metrics UnblendedCost --group-by Type=COST_CATEGORY,Key=companyasaasprod-cost-pool
```

### Expected output [SIMULATED OUTPUT]

After the category is processed, the Cost Explorer call returns one group per pool: `direct-model`, `data`, `direct-compute`, `shared-platform`, and, if any cost escapes every rule, `unallocated`. Without split charges applied, `shared-platform` keeps its own cost there; only the Cost Categories details page shows it split. Query 13.3 on your CUR shows both columns.

### Cost exposure

Cost Categories: no charge. One Cost Explorer API request: USD 0.01. Athena: Queries 13.1 to 13.3 scan the month's CUR partition, under USD 0.01 for CompanyASaaSProd.

### Cleanup

```bash
aws cloudformation delete-stack --stack-name companyasaasprod-cost-categories --region us-east-1
```

Deleting a cost category removes it from future CUR rows. Check that no budget or report depends on it first.

## 13.7 Lab 13.2: Turn on split cost allocation for the ML cluster

**Status:** console procedure and Query 13.2. Query 13.2 [TESTED-OFFLINE] on DuckDB; the opt-in [UNTESTED].

### Prerequisites

- Access to the management account (or a standalone account). Only it can opt in, and its setting applies to every member account.
- The [Chapter 7](07-cur2-data-exports-athena.md) CUR 2.0 export, and the CompanyASaaSProd EKS cluster from [Section 13.4](#134-split-cost-allocation-data-for-shared-gpu-nodes).

### Least-privilege permissions

[`ch13-cost-categories/iam-policy-lab-13-2.json`](../ch13-cost-categories/iam-policy-lab-13-2.json) allows `ce:GetPreferences` and `ce:UpdatePreferences` (the Cost Management preferences actions; the split cost allocation page does not name its IAM actions, so treat this as [UNTESTED]), `bcm-data-exports:GetExport` on the account's exports, and the cost allocation tag actions for step 3. None of the `ce:` actions has a resource type, so they use `"Resource": "*"`.

### Execution

1. In the management account, open **Billing and Cost Management → Cost Management preferences → Split cost allocation data** and opt in to Amazon EKS. On accelerated instances the measurement is always **Resource requests**.
2. Confirm that the [Chapter 7](07-cur2-data-exports-athena.md) export includes split cost allocation data (`INCLUDE_SPLIT_COST_ALLOCATION_DATA = TRUE`).
3. Label every pod with `feature` and `cost-pool`. Activate the imported label keys as cost allocation tags.
4. After 24 hours (the guide's maximum delay), run Query 13.2. Each node's `max_daily_split_minus_parent` should be close to zero for On-Demand nodes. With Savings Plans or Reserved Instances, split cost is amortized, so compare with the parent's effective cost instead.
5. Run Query 13.1 weekly and publish `unused_share` per node.

### Expected output [SIMULATED OUTPUT]

Query 13.2 returns one row per node with `max_daily_split_minus_parent` within a few cents of zero, and the `split_line_item_*` columns are populated for pods on the ML node. [Section 13.5](#135-worked-example-companyasaasprods-ml-node) shows the split this produces for CompanyASaaSProd's node.

### Cost exposure

Opting in has no charge, but CUR grows by three records per pod per hour on accelerated nodes: (pods × average lifetime in hours × 3) × 24 records a day, by the guide's formula. That is an Athena scan cost, not a billing line, and [Chapter 7](07-cur2-data-exports-athena.md)'s partitioning keeps it small.

### Cleanup

To stop, opt out on the same preferences page. Rows already delivered stay in CUR.

## 13.8 Verification checklist

- [ ] Every line item has a `companyasaasprod-cost-pool` value other than `unallocated`, or an owner for the exception.
- [ ] Shared-cost rules come first in every category.
- [ ] Nothing downstream (tenant statements, chargeback) reads split charge results from the console; the ledger recomputes them.
- [ ] Split cost allocation data is enabled, and Query 13.2 reconciles split rows to parents.
- [ ] Bill totals exclude split rows.
- [ ] Pod requests are set for every container on shared nodes. Pods without requests get no split cost under the resource-requests option.
- [ ] Idle node capacity is reported separately with an owner, not silently spread to features.
