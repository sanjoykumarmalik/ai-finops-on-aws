# Chapter 9. Tagging Strategy and Cost Allocation Tags for AI

> **Field decision.** Which tag keys are mandatory on AI resources and principals, how are they enforced, and what do we do with cost that cannot be tagged?

## 9.1 Fewer keys, enforced

Most tagging strategies fail by ambition. A 25-key schema is agreed in a workshop, enforced nowhere, and 40 percent populated a quarter later. For AI attribution, five keys enforced at creation time beat twenty keys requested by email.

CompanyASaaSProd's schema has five mandatory keys and two conditional ones:

| Key | Values | Mandatory on | Why |
|---|---|---|---|
| `app` | `companyasaasprod`, `shared` | Every resource | Separates products |
| `env` | `prod`, `staging`, `sandbox` | Every resource (usually via account tag) | Excludes non-prod from CPSO |
| `feature` | `extraction`, `assistant`, `exception-agent`, `gl-classifier`, `shared-gateway`, `platform-observability`, `finops` | Every AI resource and every Bedrock caller role or session | The unit of CPSO (one feature, one outcome type) |
| `cost-pool` | `direct-model`, `direct-compute`, `data`, `shared-platform`, `rnd` | Every AI resource | [Chapter 4](04-the-running-workload-companyasaasprod.md)'s five pools |
| `owner` | team alias | Every resource | Who answers the anomaly page |
| `plan` | `enterprise`, `growth`, `starter` | Bedrock caller sessions; tenant-dedicated resources | Plan-level margin from the bill |
| `tenant` | tenant ID | **Only** tenant-dedicated resources (application inference profiles, dedicated endpoints) | Never on shared resources; never on high-volume principals |

Values are lowercase, hyphenated, and from a closed list stored in the repository. Tag keys are case-sensitive: `Feature` and `feature` are different keys in Cost Explorer and CUR. One typo produces a second column that silently holds part of your cost.

## 9.2 Five tag sources, one map

CUR 2.0 puts every cost allocation tag into one `tags` map and prefixes the key with its source (AWS Data Exports User Guide, "Tags column," retrieved 2026-12-10):

| Prefix | Source | Typical AI use |
|---|---|---|
| `resourceTags/` | Tags on AWS resources | Application inference profiles, SageMaker AI endpoints, knowledge bases, S3 buckets |
| `iamPrincipal/` | Tags on the IAM user or role calling Amazon Bedrock, including session tags | Feature and plan of each Bedrock call through a gateway |
| `accountTag/` | Tags on AWS accounts in AWS Organizations | Environment and cost pool for everything in an account, including credits and refunds |
| `costCategory/` | AWS Cost Categories rules | Business mappings for untaggable cost ([Chapter 13](13-cost-categories-and-split-cost-allocation.md)) |
| `userAttribute/` | IAM Identity Center user attributes | Per-employee AI tools (cost allocation using users' attributes, December 2025) |

The same key can therefore appear with several prefixes on one row, with different values. CompanyASaaSProd's rule for resolving `feature` is: resource tag first (most specific), then IAM principal tag, then cost category. Query 7.3 and Query 9.1 implement that order.

IAM principal tags have extra constraints. They reach the bill only for Amazon Bedrock inference, only when the CUR 2.0 export includes caller identity data ([Chapter 7](07-cur2-data-exports-athena.md)), and only after the principal has called Bedrock at least once and the tag key has been activated, which can take up to 24 hours for the key to appear and another 24 for activation (AWS Billing User Guide, "Using IAM principal for cost allocation," retrieved 2026-12-10). The same guide warns against high-cardinality values: "Do not use unique session IDs, timestamps, or random GUIDs as tag values."

## 9.3 Enforce at creation

Tags applied after creation miss the cost incurred before. Enforce at the API call that creates the resource.

**Service control policy.** [`ch09-tagging/scp-require-ai-tags.json`](../ch09-tagging/scp-require-ai-tags.json) denies creation of the AI resources that cost the most when untagged (application inference profiles, Provisioned Throughput, customization jobs, knowledge bases, SageMaker AI endpoints, training, processing, transform jobs, and inference components) unless the request carries `feature` and `cost-pool` tags. A third statement prevents anyone except a `finops-tag-admin` role from removing the attribution keys.

```json
{
  "Sid": "RequireFeatureTagOnAiResources",
  "Effect": "Deny",
  "Action": ["bedrock:CreateInferenceProfile", "bedrock:CreateProvisionedModelThroughput",
             "bedrock:CreateModelCustomizationJob", "bedrock:CreateKnowledgeBase",
             "sagemaker:CreateEndpoint", "sagemaker:CreateTrainingJob", "sagemaker:CreateProcessingJob",
             "sagemaker:CreateTransformJob", "sagemaker:CreateInferenceComponent"],
  "Resource": "*",
  "Condition": {"Null": {"aws:RequestTag/feature": "true"}}
}
```

**Status:** JSON validated [TESTED-OFFLINE]. Whether each listed action evaluates `aws:RequestTag` depends on the service's authorization model for that action; confirm each in the Service Authorization Reference and test in a sandbox OU before attaching to production [UNTESTED].

**Infrastructure as code.** Every CloudFormation template in this book tags its resources. A `cfn-lint` custom rule or AWS CloudFormation Guard rule that fails a pull request on a missing `feature` tag is cheaper than an SCP denial at deploy time.

**Caller roles.** For Amazon Bedrock, the "resource" that most needs tagging is the caller. The gateway role's trust policy in [Chapter 4](04-the-running-workload-companyasaasprod.md) allows session tags only with keys `plan` and `feature` and only from the closed value lists, so the gateway cannot create new values by accident.

## 9.4 Activate, then backfill

A tag on a resource is not yet a cost allocation tag. Activation is a separate step, done in the management account, per key. Cost Explorer's `UpdateCostAllocationTagsStatus` accepts up to 20 keys per call, and a key appears in `ListCostAllocationTags` only after something carries it. `StartCostAllocationTagBackfill` then applies the current activation status back to the first day of any month in the previous twelve, at most once every 24 hours (botocore 1.44.22 Cost Explorer service model documentation). Without a backfill, activation is not retroactive.

[`ch09-tagging/activate_tags.py`](../ch09-tagging/activate_tags.py) [TESTED-OFFLINE] does all three: discovers which keys exist, activates them in batches of 20, and optionally requests a backfill. Writing the test surfaced one API detail worth knowing: `BackfillFrom` must be a full ISO 8601 timestamp (`2026-01-01T00:00:00Z`, minimum length 20), not a date.

## 9.5 Cost that cannot be tagged

Some AI-related cost has no taggable resource: AWS Marketplace model charges outside Bedrock, data transfer, support, taxes, credits, some request-based charges. There are three remedies, in order of preference:

1. **Account tags**, when the cost sits in an AI-only account ([Chapter 8](08-account-structure.md)). Everything in the account inherits them.
2. **IAM principal tags**, for Amazon Bedrock inference on shared, system-defined inference profiles that cannot carry your resource tags.
3. **Cost Categories rules** for the rest ([Chapter 13](13-cost-categories-and-split-cost-allocation.md)), for example "usage type contains `DataTransfer` in account `companyasaasprod-prod-ai` → `feature = shared-gateway`."

## 9.6 Worked example: CompanyASaaSProd's first coverage report

CompanyASaaSProd ran Query 7.3 (coverage) and Query 9.1 (largest untagged AI cost) on the first month of CUR 2.0 data.

**Query 9.1 output [SIMULATED OUTPUT]:**

```
line_item_usage_account_id  line_item_product_code  line_item_resource_id  untagged_cost
111122223333                AmazonTextract                                     12,000.00
```

All Bedrock cost was covered: CompanyB's calls through its tagged application inference profile, everyone else's through the caller role's `iamPrincipal/feature` session tag. SageMaker AI was covered by endpoint tags. The gap was Amazon Textract, called from the *application* account by the Step Functions workflow, with no resource to tag. CompanyASaaSProd's fix was not a tag at all: it moved the Textract call behind the AI gateway (so it runs in the AI account and inherits the account tag `cost-pool = data`), and added a Cost Categories rule as a backstop for any Textract usage left in the application account. Coverage went from 63 percent of AI-related cost to 100 percent.

## 9.7 Lab 9.1: Activate tags and measure coverage

**Status:** [`activate_tags.py`](../ch09-tagging/activate_tags.py) and Query 9.1 [TESTED-OFFLINE] (Stubber, DuckDB on simulated data). Live execution [UNTESTED].

### Prerequisites

Management account access; CUR 2.0 table from [Chapter 7](07-cur2-data-exports-athena.md); at least one resource or principal carrying each key.

### Least-privilege permissions

[`ch09-tagging/iam-policy-lab-9-1.json`](../ch09-tagging/iam-policy-lab-9-1.json):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "CostAllocationTags",
    "Effect": "Allow",
    "Action": ["ce:ListCostAllocationTags", "ce:UpdateCostAllocationTagsStatus",
               "ce:StartCostAllocationTagBackfill", "ce:ListCostAllocationTagBackfillHistory"],
    "Resource": "*"
  }]
}
```

Add the Athena reader policy from Lab 5.1 for the query step.

### Execution

```bash
cd ch09-tagging
python3 -m pytest -q
python3 activate_tags.py --keys app env feature cost-pool owner plan tenant --backfill-from 2026-01-01
# after up to 24 hours:
CUR_TABLE=<db>.<table> PERIOD=2026-11 WORKGROUP=finops ../ch05-aws-billing/run_athena_query.sh ../ch07-cur2-athena/sql/07-03-ai-tag-coverage.sql
CUR_TABLE=<db>.<table> PERIOD=2026-11 WORKGROUP=finops ../ch05-aws-billing/run_athena_query.sh sql/09-01-untagged-ai-cost.sql
```

### Expected output [SIMULATED OUTPUT]

```
app        [('UserDefined', 'Inactive')]
env        [('UserDefined', 'Inactive')]
feature    [('UserDefined', 'Inactive')]
cost-pool  [('UserDefined', 'Inactive')]
owner      [('UserDefined', 'Inactive')]
plan       [('UserDefined', 'Inactive')]
tenant     NOT YET SEEN: tag a resource or principal first
backfill: PROCESSING from 2026-01-01
```

The script exits non-zero when any key has not been seen yet. Rerun after the missing key has been applied and used.

### Cost exposure

Three to five Cost Explorer API requests at USD 0.01 each. Athena scans as in Lab 5.1.

### Cleanup

To deactivate, call `update-cost-allocation-tags-status` with `Status=Inactive` for the keys. Deactivation stops future tagging of cost data; it does not remove tags from resources.

## 9.8 Verification checklist

- [ ] The tag schema has at most seven keys, with closed value lists in version control.
- [ ] `tenant` appears only on tenant-dedicated resources; no high-cardinality values anywhere.
- [ ] Creation of AI resources without `feature` and `cost-pool` is denied by SCP or blocked in CI.
- [ ] Bedrock caller roles carry `feature` and `plan` as principal or session tags.
- [ ] All keys are activated, with a backfill requested to the start of the reporting year.
- [ ] Query 7.3 coverage is at least 95 percent of AI-related cost; Query 9.1's top rows have owners and fixes.
- [ ] Untaggable cost is handled by account tags or Cost Categories, not left in "unallocated."
