# Chapter 10. Attributing Amazon Bedrock Usage

> **Field decision.** At what granularity do we need Amazon Bedrock attribution (account, feature, plan, tenant, request), and which mechanism delivers it at acceptable operational cost?

## 10.1 Five mechanisms, three destinations

Since 2024, AWS has added a mechanism for Bedrock attribution roughly every six months. As of December 2026 there are five, and they deliver attribution to different places:

| Mechanism | What you create | Where attribution lands | Granularity | Endpoint |
|---|---|---|---|---|
| **Account** | An AWS account | Every billing tool | Account | Any |
| **Application inference profile (AIP)** | One resource per (model, attribution value) | CUR 2.0 `resourceTags/…` and `line_item_resource_id`; Cost Explorer tags | Whatever the profile represents (tenant, feature) | `bedrock-runtime` |
| **IAM principal cost allocation** | Tags on caller roles or sessions; CUR 2.0 caller identity option | CUR 2.0 `line_item_iam_principal`, `iamPrincipal/…`; Cost Explorer `IAM_PRINCIPAL` dimension and tags | Role or session-tag combination | `bedrock-runtime` inference |
| **Projects** | A Bedrock project with tags | CUR 2.0 and Cost Explorer tags | Project | Documented for `bedrock-mantle`; the Converse API also accepts `projectIdentifier` |
| **Request metadata** | Nothing; up to 16 key-value pairs per request | **Model invocation logs only.** Never CUR or Cost Explorer | Request | `bedrock-runtime` (not `bedrock-mantle`) |

Each row comes from the Amazon Bedrock User Guide, the AWS Billing and Cost Management guides, and the Cost Explorer and Bedrock API models. Three facts from that documentation govern the design:

1. **Request metadata never reaches the bill.** The Bedrock user guide states that it "is not delivered as an AWS cost allocation tag and does not appear in AWS Cost Explorer or CUR." It is the only per-request mechanism, and it lives in invocation logs.
2. **CUR has no per-request rows.** CUR aggregates by usage type, operation, resource, and principal over an hour or a day. Per-request cost must be computed ([Chapter 12](12-joining-telemetry-to-the-bill.md)).
3. **Cost Explorer strips session names.** When grouping by `IAM_PRINCIPAL`, Cost Explorer "removes the session name from an assumed role" (botocore 1.44.22 Cost Explorer documentation). Session *tags* survive as `iamPrincipal/` tags; session *names* do not, in Cost Explorer. CUR 2.0's `line_item_iam_principal` keeps the full assumed-role ARN including the session name, as reported by users who have enabled it.

## 10.2 Application inference profiles

An application inference profile is a resource that wraps a foundation model or a system-defined inference profile and can carry your tags. Calls made with the profile's ARN as `modelId` are billed with the profile's ARN as `line_item_resource_id` and its tags in the `tags` map.

**Strengths.** Exact attribution from the bill, to the cent, with no telemetry. Works with every tool that reads resource tags, including AWS Budgets and Cost Anomaly Detection.

**Costs.** One resource per (model, attribution value). CompanyASaaSProd would need 415 tenants × 3 features × (1 to 2 models) ≈ 1,600 profiles to attribute every tenant this way, each one created, tagged, granted in IAM, and garbage-collected when a tenant leaves or a model changes. Application profiles also cannot be used with non-default Bedrock Projects (Converse API documentation in botocore 1.44.22).

**Use them for:** a small number of high-value attribution targets: enterprise tenants, regulated workloads, a feature whose budget must be enforced on its own.

## 10.3 IAM principal cost allocation

Since April 2026, Amazon Bedrock inference costs can be attributed to the calling IAM user or role, and to that principal's tags, in CUR 2.0 and Cost Explorer (AWS What's New, 2026-04-09). Three settings are needed, all in the management account: tag the principals, activate the tag keys as cost allocation tags, and create a CUR 2.0 export with **Include caller identity (IAM principal) allocation data** (table configuration `INCLUDE_IAM_PRINCIPAL_DATA = TRUE`; data from 2026-04-08). Cost Explorer added an `IAM_PRINCIPAL` dimension and an AI cost dashboard at re:Invent 2026. In the API, grouping by `IAM_PRINCIPAL` is allowed only when the request filters on an AI usage type group such as `Bedrock: Inference Model (Token)`, and only as the single group-by.

**The gateway pattern.** Behind a shared gateway, every call comes from one role. Without more design, all cost lands on that role. The AWS Cloud Financial Management blog recommends either distinct roles or **session tags**: the gateway calls `AssumeRole` with tags such as `feature=extraction, plan=enterprise`, and Bedrock records the session's tags. Session tags can override or add to the role's tags but cannot remove them.

**Strengths.** No per-model resources. One role, a handful of session-tag combinations, and every Bedrock model and profile is covered.

**Costs.** CUR rows multiply by the number of distinct identities per model, so keep session-tag combinations few. Tags appear for activation only after a principal has called Bedrock, and activation takes up to 24 hours. The mechanism covers Bedrock inference only.

**Use it for:** feature and plan attribution of all Bedrock traffic, as CompanyASaaSProd does with nine session-tag combinations (3 features × 3 plans).

## 10.4 Request metadata

`requestMetadata` (Converse, ConverseStream) or the `X-Amzn-Bedrock-Request-Metadata` header (InvokeModel, InvokeModelWithResponseStream, since May 2026) attaches up to 16 key-value pairs per request, keys and values up to 256 characters, recorded in model invocation logs under `requestMetadata`, only if invocation logging is enabled in that Region. Bedrock does not enforce it; requests without metadata succeed. Do not put PII in it; it is stored in the logs.

**Use it for:** tenant ID, trace ID, outcome type: everything high-cardinality. It is the only way to reach per-request and per-tenant attribution for the long tail, by joining logs to the bill ([Chapter 12](12-joining-telemetry-to-the-bill.md)).

## 10.5 Projects

Bedrock Projects are a workload boundary with tags that flow to CUR 2.0 and Cost Explorer. The Bedrock user guide (retrieved 2026-12-10) documents them for the `bedrock-mantle` endpoint (Responses and Chat Completions APIs) and directs `bedrock-runtime` users to application inference profiles. The botocore 1.44.22 model for the runtime Converse API also accepts a `projectIdentifier`, with the constraint that a non-default project requires a foundation model or system-defined profile as the target. Treat runtime support as something to verify in your account: make tagged calls with a project, then confirm the project's tags in CUR 2.0 before designing around it. Projects are attractive because one project spans all models, avoiding the per-model resource growth of application profiles.

## 10.6 The decision

CompanyASaaSProd's attribution design, which other multi-tenant platforms can adopt with their own numbers:

| Question | Answer from | Mechanism |
|---|---|---|
| How much does AI cost, prod versus non-prod? | Bill | Account ([Chapter 8](08-account-structure.md)) |
| How much does each feature cost? | Bill | IAM principal session tag `feature` |
| How much does each plan cost? | Bill | IAM principal session tag `plan` |
| How much does CompanyB cost? | Bill | Application inference profiles tagged `tenant=t-companyb` |
| How much does any other tenant cost? | Bill + logs | Request metadata `tenant_id`, joined in [Chapter 12](12-joining-telemetry-to-the-bill.md) |
| How much did this invoice cost? | Bill + logs | Request metadata `trace_id`, joined in [Chapter 12](12-joining-telemetry-to-the-bill.md) |

The rule of thumb: **put a key on the bill when you will budget, alarm, or contract on it; put it in logs when you will only analyze it.** Bill-level keys are exact and work with every AWS cost tool, but each one costs resources or row count. Log-level keys are free and unlimited, but require the join.

## 10.7 Worked example: where CompanyASaaSProd's Bedrock dollars are attributed

Query 10.1 classifies every Bedrock dollar by the mechanism that attributes it. On CompanyASaaSProd's simulated November data [SIMULATED OUTPUT, scaled to full volume]:

```
mechanism       feature     plan        tenant   cost
tenant_profile  extraction  enterprise  t-companyb 6,890
principal_tags  extraction  starter              4,010
principal_tags  extraction  growth               2,860
principal_tags  assistant   growth                  30
principal_tags  assistant   enterprise              15
principal_tags  assistant   starter                 10
```

Every dollar has a feature and a plan from the bill. Half the extraction cost has an exact tenant from the bill (CompanyB). The rest needs the [Chapter 12](12-joining-telemetry-to-the-bill.md) join to reach tenants. Note that the `starter` plan's cost mixes CompanyD and 412 long-tail tenants; the bill alone cannot split them.

## 10.8 Lab 10.1: Create tenant profiles and read spend by principal

**Status:** [`tenant_profiles.py`](../ch10-bedrock-attribution/tenant_profiles.py), [`ce_ai_spend.py`](../ch10-bedrock-attribution/ce_ai_spend.py) [TESTED-OFFLINE] with botocore Stubber; Query 10.1 [TESTED-OFFLINE] on DuckDB. Live execution [UNTESTED].

### Prerequisites

- Lab 4.1 deployed (caller role with session tags, invocation logging).
- [Chapter 7](07-cur2-data-exports-athena.md) export with caller identity data; tag keys `feature`, `plan`, `tenant` activated (Lab 9.1).
- At least one day of traffic through the gateway.

### Least-privilege permissions

AI account (profiles), [`ch10-bedrock-attribution/iam-policy-lab-10-1.json`](../ch10-bedrock-attribution/iam-policy-lab-10-1.json):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "ManageTenantProfiles",
    "Effect": "Allow",
    "Action": ["bedrock:CreateInferenceProfile", "bedrock:ListInferenceProfiles",
               "bedrock:GetInferenceProfile", "bedrock:TagResource"],
    "Resource": ["arn:aws:bedrock:us-east-1:ACCOUNT_ID:application-inference-profile/*",
                 "arn:aws:bedrock:us-east-1:ACCOUNT_ID:inference-profile/*",
                 "arn:aws:bedrock:*::foundation-model/*"]
  }]
}
```

Management account (spend): `ce:GetCostAndUsage`. Add the new profile ARNs to the caller role's `bedrock:InvokeModel` resources.

### Execution

```bash
cd ch10-bedrock-attribution
python3 -m pytest -q
python3 tenant_profiles.py --region us-east-1                     # AI account
python3 ce_ai_spend.py --start 2026-11-01 --end 2026-12-01        # management account
CUR_TABLE=<db>.<table> PERIOD=2026-11 WORKGROUP=finops \
  ../ch05-aws-billing/run_athena_query.sh sql/10-01-attribution-mechanism-coverage.sql
```

### Expected output [SIMULATED OUTPUT]

```
{
  "ll-extraction-t-companyb-claude-haiku-4-5-2025": "arn:aws:bedrock:us-east-1:222233334444:application-inference-profile/k8x2examplep",
  "ll-assistant-t-companyb-nova-lite": "arn:aws:bedrock:us-east-1:222233334444:application-inference-profile/p3m9examplez"
}
Bedrock token spend by IAM principal, 2026-11-01 to 2026-12-01 (UnblendedCost)
  arn:aws:iam::222233334444:role/companyasaasprod-bedrock-caller                     13,818.00
Bedrock token spend by model, 2026-11-01 to 2026-12-01 (UnblendedCost)
  Claude Haiku 4.5                                                                   13,818.00
```

The principal row shows the role, not the session: Cost Explorer strips session names. Use the `iamPrincipal/feature` and `iamPrincipal/plan` tags (Cost Explorer tag grouping, or Query 10.1) to see the split.

### Cost exposure

Application inference profiles have no standing charge. Cost Explorer: two requests at USD 0.01 each. Athena as in Lab 5.1.

### Cleanup

```bash
aws bedrock delete-inference-profile --inference-profile-identifier <arn> --region us-east-1
```

Delete a profile only after removing it from the gateway's routing table; calls to a deleted profile fail.

## 10.9 Verification checklist

- [ ] Each attribution question has an assigned mechanism ([Section 10.6](#106-the-decision) table).
- [ ] Application inference profiles exist only for targets you budget or contract on, and each is tagged.
- [ ] The gateway assumes its caller role with a small, closed set of session-tag combinations.
- [ ] CUR 2.0 includes caller identity data, and principal tag keys are activated.
- [ ] Every Bedrock request carries `tenant_id` and `trace_id` in request metadata; invocation logging is on in every Region you call.
- [ ] Query 10.1 shows no `unattributed` or `principal_only` Bedrock cost.
- [ ] If you plan to use Projects on `bedrock-runtime`, you have confirmed project tags in CUR 2.0 with a test.
