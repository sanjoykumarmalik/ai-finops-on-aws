# Chapter 8. Account Structure for AI Workloads

> **Field decision.** Do we separate AI workloads by environment, by tenant tier, or by team, and what does each choice do to attribution, quotas, and blast radius?

## 8.1 The account is the cheapest attribution key

Every billing tool AWS offers can group cost by account. No tag needs activating, no telemetry needs joining, no allocation rule needs approving. An account boundary is also a quota boundary (most Amazon Bedrock and SageMaker AI quotas are per account per Region), a security boundary, and the unit at which service control policies (SCPs) apply. So the first FinOps design decision for an AI platform is not a tag schema. It is where the account lines go.

Account boundaries are also the most expensive key to change. Moving a production workload between accounts means migrating data, roles, endpoints, and quotas. Decide once, early, and use tags ([Chapter 9](09-tagging-strategy.md)) and caller identity ([Chapter 10](10-attributing-bedrock-usage.md)) for the finer splits.

## 8.2 Three layouts

| Layout | AI accounts | Attribution from the bill | Quota isolation | Blast radius | Overhead |
|---|---|---|---|---|---|
| **A. By environment** | `ai-prod`, `ai-staging`, `ai-sandbox` | AI versus non-AI, prod versus non-prod, for free | One pool per environment; tenants share | Environment | Low |
| **B. By tenant tier** | `ai-prod-shared`, `ai-prod-<dedicated tenant>`… | A dedicated tenant's whole cost, for free | Dedicated tenants get their own quotas | Tenant | Medium; grows with dedicated tenants |
| **C. By team** | `ai-team-<name>` per product team | Team cost, for free | Per team | Team | High; duplicated platform |

CompanyASaaSProd uses **layout A with one exception from layout B**. Everything AI runs in `companyasaasprod-prod-ai`, except that the contract with CompanyB, the enterprise tenant, requires that its documents are processed in an isolated account. CompanyB therefore gets `companyasaasprod-prod-ai-companyb` in Year 2. Until then, CompanyB's traffic is isolated by IAM role and application inference profile inside the shared AI account.

Layout C is common in large enterprises where AI is an internal capability rather than a product. It makes team chargeback trivial and makes shared-platform cost painful: each team account runs its own gateway, logging, and evaluation stack, and the platform team cannot share prompt caches, Provisioned Throughput, or commitments across them. If you choose C, centralize the platform services in one account and charge them back ([Chapter 44](44-allocating-shared-platform-costs.md)).

## 8.3 Quotas are a cost control

Account-level quotas are blunt, but they are the only spend limit that AWS enforces in real time without any code. Two quota facts shape the account decision for Amazon Bedrock:

1. **Tokens-per-minute (TPM) and requests-per-minute quotas are per account, per Region, per model** (or per inference profile). Tenants that share an account share these quotas. A noisy tenant throttles the others.
2. **Throttling reserves input tokens plus `max_tokens` when the request starts.** The Amazon Bedrock runtime metrics page says that throttling is "based on the upfront reservation of input tokens plus `max_tokens`" and that the `EstimatedTPMQuotaUsage` metric is an approximation (Amazon Bedrock User Guide, retrieved 2026-12-10). An extraction call that writes 800 tokens but sets `max_tokens` to 1,500 consumes quota for 1,500.

### Worked example 8.1: Will CompanyASaaSProd's month-end fit in one account?

**Assumptions [ILLUSTRATIVE]:** the busiest day of the month (month-end) carries 3 times the average daily volume, concentrated in 10 business hours. Each extraction reserves 6,000 input tokens plus `max_tokens`. Retries add 4.5 percent.

**Formula 8.1. Reserved TPM at peak**

```
requests_per_min = (invoices_per_month / 30 × peak_day_factor) / (busy_hours × 60) × (1 + retry_rate)
reserved_TPM     = requests_per_min × (input_tokens + max_tokens)
```

[`ch08-accounts/quota_headroom.py`](../ch08-accounts/quota_headroom.py) [TESTED-OFFLINE]:

```
max_tokens=1500 peak_day_factor=3.0 busy_hours=10.0
  t-companyb    104.5 req/min      783,750 reserved TPM
  t-companyc     43.5 req/min      326,562 reserved TPM
  t-companyd      8.7 req/min       65,313 reserved TPM
  t-longtail     52.2 req/min      391,875 reserved TPM
  TOTAL                           1,567,500 reserved TPM
```

Lowering `max_tokens` to 1,000, which still covers the 99.9th percentile of CompanyASaaSProd's measured output length, reduces the reserved peak to 1,463,000 TPM, 7 percent less, at no cost and no quality risk. That is quota you do not need to request, and a reason to treat `max_tokens` as a budget parameter ([Chapter 26](26-prompt-and-output-token-budgets.md)), not a safety margin.

Compare the result with your account's quotas ([`ch08-accounts/bedrock_quotas.sh`](../ch08-accounts/bedrock_quotas.sh)). Default quotas differ by model and Region and change over time; read them from Service Quotas rather than from documentation. If the shared account cannot hold the peak, you have four options, in rising order of cost: reduce reserved tokens, spread load (batch the non-urgent tenants, [Chapter 28](28-batch-inference.md)), request a quota increase, or move a tenant to its own account, which also gives it its own quota.

## 8.4 Guardrails by account

SCPs let you set different spending rules for different accounts without touching application code. CompanyASaaSProd attaches [`ch08-accounts/scp-ai-sandbox-guardrails.json`](../ch08-accounts/scp-ai-sandbox-guardrails.json) to the sandbox organizational unit:

| Statement | Effect | Why |
|---|---|---|
| `DenyCapacityCommitmentsInSandbox` | No Provisioned Throughput, SageMaker training plans, EC2 Capacity Blocks, or Savings Plans purchases | Commitments run for months; a sandbox experiment must not create one |
| `DenyBedrockOutsideApprovedRegions` | Invocation only in `us-east-1` and `us-west-2` | Keeps data residency and pricing assumptions valid |
| `DenyUnapprovedFoundationModels` | Only listed models (and inference profiles) | Prevents a sandbox from defaulting to the most expensive model |
| `DenyLargeGpu…` (two statements) | No P4, P5, P6, or Trainium instances in EC2 or SageMaker AI | The largest accelerated instances cost tens of dollars per hour each |

Two notes on the model statement. First, it allows every inference profile ARN, because invoking through a cross-Region profile is also authorized against the underlying foundation model ARN in the destination Region, so the foundation-model deny still applies to unapproved models reached through a profile. Test this in your sandbox before relying on it. Second, SCPs never grant permissions; they cap what IAM policies in the account can grant.

**Status:** SCP JSON validated for syntax and size (1,612 bytes minified, under the 5,120-byte SCP limit) [TESTED-OFFLINE]. Effect in an organization [UNTESTED].

## 8.5 Account metadata for cost reports

Account names and IDs are not enough for reports. Tag each AI account in AWS Organizations with `env`, `app`, `cost-pool`, and `owner`. Since December 2025, account tags can be activated as cost allocation tags; they then apply to all usage in the account, including line items that cannot carry resource tags, such as credits, refunds, and some service charges, and they appear in CUR 2.0 with the `accountTag/` prefix (AWS Billing User Guide, "Using account tags for cost allocation"; AWS What's New, December 2025). Activate them from the management account under **Cost Allocation Tags**, filtered to account tags.

CompanyASaaSProd's account tags:

| Account | `env` | `app` | `cost-pool` | `owner` |
|---|---|---|---|---|
| `companyasaasprod-prod-app` | prod | companyasaasprod | product | app-team |
| `companyasaasprod-prod-ai` | prod | companyasaasprod | ai-platform | ai-platform-team |
| `companyasaasprod-staging-ai` | staging | companyasaasprod | ai-platform | ai-platform-team |
| `companyasaasprod-sandbox-ai` | sandbox | companyasaasprod | rnd | ai-platform-team |
| `companyasaasprod-shared-network` | prod | shared | shared-platform | platform-team |

## 8.6 Lab 8.1: Check account-level AI spend and quota headroom

**Status:** [`quota_headroom.py`](../ch08-accounts/quota_headroom.py) and SCP checks [TESTED-OFFLINE]; [`bedrock_quotas.sh`](../ch08-accounts/bedrock_quotas.sh) [UNTESTED].

### Prerequisites

Python 3.11+ and `pyyaml`. For step 2, AWS CLI v2 in the AI account. For step 3, access to the management account.

### Least-privilege permissions

[`ch08-accounts/iam-policy-lab-8-1.json`](../ch08-accounts/iam-policy-lab-8-1.json). Step 2: `servicequotas:ListServiceQuotas`. Step 3: `organizations:CreatePolicy` limited to service control policies, and `organizations:AttachPolicy`, `organizations:DescribePolicy`, `organizations:DetachPolicy` and `organizations:DeletePolicy` on OUs and service control policies of the organization (management account).

### Execution

```bash
cd ch08-accounts
python3 -m pytest -q                                      # 3 tests
python3 quota_headroom.py --max-tokens 1000               # step 1: your peak, with your numbers
REGION=us-east-1 ./bedrock_quotas.sh                      # step 2: compare with your quotas
# step 3 (management account): create and attach the sandbox SCP
POLICY_ID=$(aws organizations create-policy --name ai-sandbox-guardrails --type SERVICE_CONTROL_POLICY \
  --description "AI FinOps on AWS ch08" --content file://scp-ai-sandbox-guardrails.json \
  --query Policy.PolicySummary.Id --output text)
aws organizations attach-policy --policy-id "$POLICY_ID" --target-id <sandbox-ou-id>
```

### Expected output [SIMULATED OUTPUT]

Step 2, one line per matching quota:

```
On-demand model inference tokens per minute for Anthropic Claude Haiku 4.5   <value>   True
...
```

Read the value and the `Adjustable` flag; compare with the TOTAL from step 1.

### Cost exposure

None. Service Quotas and Organizations have no charge for these calls.

### Cleanup

```bash
aws organizations detach-policy --policy-id "$POLICY_ID" --target-id <sandbox-ou-id>
aws organizations delete-policy --policy-id "$POLICY_ID"
```

## 8.7 Verification checklist

- [ ] AI workloads run in accounts separate from the application, at least per environment.
- [ ] Each AI account is tagged in AWS Organizations, and the account tags are activated for cost allocation.
- [ ] Peak reserved TPM per model is computed with Formula 8.1 and compared with the account's quotas.
- [ ] `max_tokens` is set from measured output lengths, not as a generous default.
- [ ] Sandbox accounts cannot buy commitments, launch the largest accelerated instances, or call unapproved models.
- [ ] Tenants that need isolation by contract have their own account, or a dated plan for one.
