# Chapter 4. The Running Workload: CompanyASaaSProd

> **Field decision.** Which identifiers must travel with every request so that cost can be attributed to a tenant, a feature, and an outcome later, and which AWS mechanism carries each one?

CompanyASaaSProd is fictional. Its architecture, volumes, and quality numbers are **[ILLUSTRATIVE]**, chosen to be realistic for a mid-size B2B SaaS company. Its prices are **[MEASURED]** from the AWS Price List on 2026-12-10. Every later chapter changes one part of CompanyASaaSProd and measures the effect on CPSO. All assumptions live in one file, [`common/companyasaasprod_assumptions.yaml`](../common/companyasaasprod_assumptions.yaml), so that a change in one chapter flows through every calculator.

## 4.1 The business

CompanyASaaSProd sells accounts-payable automation to mid-market and enterprise companies. Customers forward supplier invoices (PDF, image, or e-invoice) to a tenant-specific mailbox or S3 prefix. CompanyASaaSProd extracts the invoice, validates it against the customer's supplier master and purchase orders, posts it to the customer's ERP, and routes anything it cannot handle to the customer's AP specialists, who work inside CompanyASaaSProd's review UI. CompanyASaaSProd's own staff also review invoices for customers on the Enterprise plan under a managed-service agreement; that labor is CompanyASaaSProd's cost.

Three AI features produce three outcome types:

| Feature | Outcome type | Monthly volume | Primary AI services |
|---|---|---|---|
| Invoice extraction | `invoice_posted` | 1,200,000 submitted invoices | Amazon Textract (OCR), Amazon Bedrock (Claude Haiku 4.5) |
| AP policy assistant (RAG) | `policy_question_answered` | 180,000 questions | Amazon Bedrock Knowledge Bases, embeddings, Amazon Nova models |
| Exception-resolution agent | `exception_resolved` | 54,000 exceptions | Amazon Bedrock AgentCore, Amazon Bedrock models, tools over the ERP API |

A fourth, non-generative model runs on Amazon SageMaker AI: a general-ledger (GL) code classifier that assigns each invoice line to an account. It serves the extraction feature and is the vehicle for the SageMaker AI and GPU chapters (Part VI).

## 4.2 Tenants

| Tenant ID | Name | Plan | Invoices per month | Avg pages | SLA | Who reviews |
|---|---|---|---|---|---|---|
| `t-companyb` | CompanyB | Enterprise | 600,000 | 2.1 | 30 min | CompanyASaaSProd staff (managed) |
| `t-companyc` | CompanyC | Growth | 250,000 | 3.4 | 4 business hours | Customer staff |
| `t-companyd` | CompanyD | Starter | 50,000 | 1.6 | 4 business hours | Customer staff |
| `t-longtail` | 412 smaller tenants (aggregated) | Starter | 300,000 | 1.8 | 4 business hours | Customer staff |

The distribution is deliberately skewed: one tenant is half the volume, and 412 tenants are a quarter of it. This is the shape that breaks naive attribution. Creating one AWS resource per tenant works for CompanyB and is unmanageable for the long tail; allocating by invoice count is fair for extraction and unfair for the policy assistant, where CompanyC's staff ask four times as many questions per invoice as anyone else.

Because customer staff review invoices on the Growth and Starter plans, human review is CompanyASaaSProd's cost only for CompanyB. The book nevertheless includes review cost for all tenants in CPSO, because a model change that pushes work onto customer staff is a product-quality regression that shows up later as churn. [Chapter 50](50-chargeback-and-pricing-ai-features.md) separates *CompanyASaaSProd's* cost per outcome (for margin) from *total* cost per outcome (for design decisions).

## 4.3 Architecture

```
                      ┌──────────────────────────── account: companyasaasprod-prod-app ─────────────────────────────┐
 Supplier invoice ──► │ S3 intake  s3://…-intake/tenant=<id>/…   ──►  EventBridge  ──►  Step Functions (per invoice) │
 (mail or upload)     │                                                     │                                       │
                      │   ┌─────────────────────────────────────────────────┼───────────────────────────────┐      │
                      │   │ 1 OCR: Amazon Textract   2 Extract: AI gateway ─┼──► Bedrock (ai account)      │      │
                      │   │ 3 Classify GL: SageMaker AI endpoint (ai acct)  │   4 Validate (Lambda)        │      │
                      │   │ 5 Post to ERP (Lambda)   6 Review queue (SQS + review UI on ECS)               │      │
                      │   └──────────────────────────────────────────────────────────────────────────────────┘      │
                      │ Outcome events (EMF) ──► CloudWatch       Traces ──► AWS X-Ray                             │
                      └────────────────────────────────────────────────────────────────────────────────────────────┘
                      ┌──────────────────────────── account: companyasaasprod-prod-ai ──────────────────────────────┐
                      │ AI gateway (ECS Fargate): auth, quotas, routing, attribution, retries                   │
                      │   assumes role companyasaasprod-bedrock-caller with session tags {plan, feature}        │
                      │ Amazon Bedrock: inference profiles (shared + application profiles for enterprise)       │
                      │ Bedrock Knowledge Bases + vector store (policy assistant)                                 │
                      │ Bedrock AgentCore Runtime (exception agent)                                              │
                      │ SageMaker AI endpoint with inference components (GL classifier)                          │
                      │ Model invocation logs ──► S3 + CloudWatch Logs                                           │
                      └────────────────────────────────────────────────────────────────────────────────────────┘
                      ┌──────────── account: companyasaasprod-payer (management) ────────────┐
                      │ CUR 2.0 export ──► S3 ──► Athena; Cost Explorer; Budgets;       │
                      │ Cost Anomaly Detection; Cost Categories                         │
                      └─────────────────────────────────────────────────────────────────┘
```

Three design choices matter for cost:

1. **All model calls go through one gateway.** No application code calls Amazon Bedrock directly. The gateway is where attribution keys are attached, quotas are enforced, retries are counted, and routing decisions are made. Its own cost (ECS tasks, load balancer, logs) is a shared platform cost allocated in Chapter 44.
2. **AI services run in their own account.** Separating `companyasaasprod-prod-ai` makes AI spend visible at the account level in every billing tool on day one, isolates Bedrock and SageMaker AI service quotas from the application, and gives a clean boundary for IAM principal attribution. [Chapter 8](08-account-structure.md) compares this with alternatives.
3. **Outcomes are emitted by the workflow, not by the model call.** The Step Functions workflow emits the outcome event ([Chapter 2](02-defining-successful-outcomes.md)) at its terminal state, with the same `trace_id` that the gateway passed to Bedrock as request metadata. That shared identifier is what [Chapter 12](12-joining-telemetry-to-the-bill.md) uses to join outcomes to cost.

## 4.4 Attribution keys

Every request carries the same keys from intake to bill. Each key has exactly one carrier per AWS mechanism.

| Key | Example | Cardinality | CUR 2.0 (via tags) | Invocation logs (`requestMetadata`) | CloudWatch metric dimension | Logs / traces |
|---|---|---|---|---|---|---|
| `app` | `companyasaasprod` | 1 | resource tag, account | yes | no (namespace) | yes |
| `env` | `prod` | 3 | resource tag, account | no | no | yes |
| `feature` | `extraction` | 4 | resource tag, **IAM session tag** | yes | yes (`Service`) | yes |
| `plan` | `enterprise` | 3 | **IAM session tag**, resource tag on application profiles | yes | yes (`Plan`) | yes |
| `tenant_id` | `t-companyb` | 415 | resource tag **only** on enterprise application profiles | yes | **no** | yes |
| `outcome_type` | `invoice_posted` | 3 | no | yes | yes | yes |
| `model_key` | `claude-haiku-4-5` | ~5 | via usage type | via `modelId` | yes (`Model`) | yes |
| `trace_id` | `1-6758a1f2-…` | per request | **no** | yes | **no** | yes |

Read the table by column. CUR 2.0 receives only low-cardinality keys, because every distinct tag value splits cost rows and the AWS guidance for IAM principal attribution explicitly recommends low-cardinality values. Invocation logs receive everything except environment (which is implied by the account). Metrics receive only keys someone alarms on. Logs and traces receive everything.

The consequence is a two-level attribution model that the rest of the book builds on:

- **Level 1, from the bill:** cost by account, feature, plan, model, and (for enterprise tenants) tenant, straight from CUR 2.0. Exact to the cent, daily or hourly.
- **Level 2, from telemetry:** cost by tenant and by outcome for everyone else, computed by distributing Level 1 cost in proportion to measured tokens from invocation logs ([Chapter 12](12-joining-telemetry-to-the-bill.md)). Exact to the measurement error of the logs, which [Chapter 12](12-joining-telemetry-to-the-bill.md) quantifies.

## 4.5 Tracing one invoice

Follow invoice `inv-000123` for CompanyB through the system. This is the transaction the book returns to in Chapters 11, 12, and 45.

| Step | Service | Cost driver | Attribution carrier |
|---|---|---|---|
| 1. Arrives in `s3://…-intake/tenant=t-companyb/2026/12/10/inv-000123.pdf` | Amazon S3 | PUT request, storage | Bucket tags; prefix = tenant |
| 2. Workflow starts, `trace_id` created | AWS Step Functions | State transitions | Execution input |
| 3. OCR, 2 pages | Amazon Textract | Pages | Workflow cost ledger (pages × price) |
| 4. Extraction attempt 1 via gateway | Amazon Bedrock, application inference profile `companyasaasprod-extraction-t-companyb-haiku45` | 6,012 input, 781 output tokens | Resource tags `tenant=t-companyb`, session tags `plan=enterprise, feature=extraction`, `requestMetadata` with `trace_id` |
| 5. GL classification, 4 lines | SageMaker AI endpoint | Instance-hours (shared) | Inference-component share ([Chapter 32](32-multi-tenant-hosting-with-inference-components.md)) |
| 6. Validation passes | AWS Lambda | Invocations, GB-seconds | Function tags |
| 7. Posted to ERP | AWS Lambda | Invocations | Function tags |
| 8. Outcome event `Succeeded`, latency 5.2 s | CloudWatch (EMF) | Log ingestion, 8 metrics (shared) | EMF properties `tenant_id`, `trace_id` |
| 9. 30 days pass with no reversal | | | Success becomes final |

By [Chapter 12](12-joining-telemetry-to-the-bill.md) every row of this table has a dollar figure, and the sum for `inv-000123` is reconcilable to the AWS invoice.

## 4.6 Cost pools

CompanyASaaSProd's attributable cost divides into five pools. Every later chapter says which pool it reduces.

| Pool | Examples | Allocation basis |
|---|---|---|
| **Direct model** | Bedrock tokens, embeddings, guardrails, batch jobs | Tokens per request (Level 2), tags (Level 1) |
| **Direct compute** | SageMaker AI endpoints, training jobs, AgentCore runtime | Instance-hours or vCPU-hours by tenant share |
| **Data** | S3, Textract, vector store, Glue jobs | Pages, documents, queries |
| **Shared platform** | Gateway, logging, observability, CI/CD for AI, evaluation | Allocation keys ([Chapter 44](44-allocating-shared-platform-costs.md)) |
| **Human and rework** | Review minutes, escape rework | Outcome events |

## 4.7 Lab 4.1: Deploy the attribution foundation

This lab creates the resources that make CompanyASaaSProd attributable from the first Bedrock call: an invocation log bucket and log group, the Bedrock logging role, one application inference profile for CompanyB's extraction traffic, and the caller role that the gateway assumes with session tags. It then makes one attributable call.

**Status:** Template passes `cfn-lint` 1.62.0 (which validates the `AWS::Bedrock::ApplicationInferenceProfile` resource schema). [`gateway_call.py`](../ch04-companyasaasprod/gateway_call.py) request shapes [TESTED-OFFLINE] with botocore Stubber. Deployment and live call [UNTESTED].

### Prerequisites

- An AWS account used for AI workloads (a sandbox account is fine), Region `us-east-1`.
- Access to Claude Haiku 4.5 through the US geographic inference profile. Check with `aws bedrock get-inference-profile --inference-profile-identifier us.anthropic.claude-haiku-4-5-20251001-v1:0 --region us-east-1`.
- An IAM role that will act as the gateway principal, or your own role for the lab (its ARN is the `GatewayPrincipalArn` parameter). That principal needs `sts:AssumeRole` and `sts:TagSession` on `companyasaasprod-bedrock-caller`.
- **Check for an existing invocation logging configuration** in the Region. The setting is one per account per Region; step 2 replaces it.

```bash
aws bedrock get-model-invocation-logging-configuration --region us-east-1
```

### Setup

```bash
cd ch04-companyasaasprod
python3 -m pytest -q                      # 3 offline tests
cfn-lint companyasaasprod-attribution-foundation.yaml
```

### Least-privilege permissions

- **Operator** (deploys and cleans up): [`ch04-companyasaasprod/iam-policy-lab-4-1-operator.json`](../ch04-companyasaasprod/iam-policy-lab-4-1-operator.json), scoped to the stack name, bucket prefix, log group, two role-name patterns, application inference profiles, and the Haiku 4.5 profile and model. The invocation logging actions are Region-level settings and are granted on `*`.
- **Bedrock logging role** (in the template): `logs:CreateLogStream` and `logs:PutLogEvents` on one log stream, trusted only by `bedrock.amazonaws.com` with `aws:SourceAccount` and `aws:SourceArn` conditions, following the Amazon Bedrock user guide.
- **Bucket policy** (in the template): `s3:PutObject` for `bedrock.amazonaws.com` on the `BedrockModelInvocationLogs` prefix only, with the same conditions. ACLs are disabled (`BucketOwnerEnforced`), which the bucket policy requires.
- **Caller role** (in the template): `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` on the CompanyB application profile, the shared system profile, and the underlying foundation model. Its trust policy allows session tags only with keys `plan` and `feature` and only the listed values, so the gateway cannot invent high-cardinality tags.

### Execution

```bash
# 1. Deploy
aws cloudformation deploy --region us-east-1 \
  --stack-name companyasaasprod-ch04 \
  --template-file companyasaasprod-attribution-foundation.yaml \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides GatewayPrincipalArn=arn:aws:iam::<ACCOUNT_ID>:role/<your-gateway-or-lab-role>

# 2. Turn on model invocation logging for the Region (replaces any existing config)
./enable_invocation_logging.sh

# 3. One attributable call through the CompanyB application inference profile
COMPANYB=$(aws cloudformation describe-stacks --stack-name companyasaasprod-ch04 --region us-east-1 \
  --query "Stacks[0].Outputs[?OutputKey=='CompanyBExtractionProfileArn'].OutputValue" --output text)
CALLER=$(aws cloudformation describe-stacks --stack-name companyasaasprod-ch04 --region us-east-1 \
  --query "Stacks[0].Outputs[?OutputKey=='CallerRoleArn'].OutputValue" --output text)
python3 gateway_call.py --caller-role-arn "$CALLER" --companyb-profile-arn "$COMPANYB" \
  --tenant-id t-companyb --plan enterprise

# 4. Find the call in the invocation log by tenant (allow 1-5 minutes for delivery)
aws logs start-query --region us-east-1 --log-group-name /companyasaasprod/bedrock/invocations \
  --start-time $(date -u -d '-1 hour' +%s) --end-time $(date -u +%s) \
  --query-string 'fields @timestamp, modelId, identity.arn, requestMetadata.tenant_id, requestMetadata.trace_id, input.inputTokenCount, output.outputTokenCount | filter requestMetadata.app = "companyasaasprod" | sort @timestamp desc | limit 5'
# then: aws logs get-query-results --query-id <id> --region us-east-1
```

### Expected output [SIMULATED OUTPUT]

Step 3:

```json
{
  "model_id": "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/k8x2examplep",
  "trace_id": "1-9f3c2a1b-5e6d7c8b9a0f1e2d3c4b5a69",
  "usage": {"inputTokens": 71, "outputTokens": 96, "totalTokens": 167},
  "latencyMs": 1180,
  "stopReason": "end_turn"
}
```

Step 4 returns one row whose `modelId` is the application inference profile ARN, whose `identity.arn` is `arn:aws:sts::111122223333:assumed-role/companyasaasprod-bedrock-caller/companyasaasprod-extraction-enterprise`, and whose `requestMetadata.tenant_id` is `t-companyb`.

Tags on the application inference profile and the caller role's session tags reach Cost Explorer and CUR 2.0 only after you activate them as cost allocation tags in the management account, and only for costs incurred after activation; allow up to 24 hours. [Chapter 7](07-cur2-data-exports-athena.md) configures the CUR 2.0 export, and [Chapter 10](10-attributing-bedrock-usage.md) verifies the tags end to end.

### Cost exposure

- One Claude Haiku 4.5 call of about 170 tokens: under USD 0.001.
- Application inference profiles have no standing charge; you pay for tokens processed through them.
- CloudWatch Logs ingestion at USD 0.50 per GB and storage at USD 0.03 per GB-month [MEASURED, `us-east-1`, 2026-12-10]; S3 storage for a few KB of logs. **The real exposure is leaving invocation logging on:** every Bedrock call in the Region, from any workload in the account, is then logged with full prompt and response text. At CompanyASaaSProd's volume (about 7 KB per extraction record × 1.2 million calls) that is roughly 8.4 GB a month, or about USD 4.20 of CloudWatch ingestion before storage, plus the S3 copy. That is cheap; storing customer invoice text where it should not be is not.

### Cleanup

```bash
aws bedrock delete-model-invocation-logging-configuration --region us-east-1
BUCKET=$(aws cloudformation describe-stacks --stack-name companyasaasprod-ch04 --region us-east-1 \
  --query "Stacks[0].Outputs[?OutputKey=='InvocationLogBucketName'].OutputValue" --output text)
aws s3 rm "s3://$BUCKET" --recursive
aws cloudformation delete-stack --stack-name companyasaasprod-ch04 --region us-east-1
aws cloudformation wait stack-delete-complete --stack-name companyasaasprod-ch04 --region us-east-1
```

If step 2 replaced an earlier logging configuration, restore it instead of deleting it.

## 4.8 Verification checklist

- [ ] Every outcome type, tenant, and feature has an entry in [`common/companyasaasprod_assumptions.yaml`](../common/companyasaasprod_assumptions.yaml) (or your equivalent).
- [ ] All model calls pass through a single gateway; no application calls Amazon Bedrock directly.
- [ ] Each attribution key has a documented carrier for CUR, invocation logs, metrics, and traces.
- [ ] Only low-cardinality keys are sent to CUR 2.0 (tags) and to metric dimensions.
- [ ] `tenant_id` and `trace_id` are present in invocation-log `requestMetadata` for every call.
- [ ] Request metadata contains no PII (opaque IDs only).
- [ ] The caller role's trust policy restricts session-tag keys and values.
- [ ] Invocation logging is enabled in every Region where Bedrock is called, with access-restricted, encrypted, retention-limited destinations.
- [ ] The traced invoice in [Section 4.5](#45-tracing-one-invoice) can be found by `trace_id` in invocation logs, outcome events, and traces.
