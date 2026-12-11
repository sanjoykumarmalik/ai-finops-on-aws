# Chapter 1. The One Decision: Cost per Successful Outcome

> **Field decision.** Which business outcome will we count as the denominator of our AI unit cost, and who signs off on its definition?

## 1.1 Three numbers that mislead

Ask an AI team what their workload costs and you will hear one of three numbers.

**Cost per token.** It is precise, published, and easy to compare across models. It is also the number least connected to value. A model that costs 3 percent as much per token can cost more than twice as much per useful result once retries, human review, and errors that slip past validation are counted. [Chapter 3](03-ai-unit-economics.md) works that case in full.

**Cost per GPU hour or per instance hour.** It is the natural unit for teams that self-host models on Amazon SageMaker AI or Amazon EC2. It says nothing about how much work each hour did. An `ml.g5.xlarge` endpoint at USD 1.408 per hour in `us-east-1` [MEASURED, AWS Price List, 2026-12-10] costs the same whether it served 40,000 requests or none.

**Monthly AI spend.** It is the number finance sees. It rises when the business succeeds and when the system fails, and you cannot tell which from the total.

Each of these is a useful input. None of them answers the question a business owner actually asks: *Are we getting more for each dollar this quarter than last?*

## 1.2 The governing metric

This book uses one metric as the governing measure of AI efficiency:

**Formula 1.1. Cost per successful outcome (CPSO)**

```
CPSO = (total attributable cost in period) / (successful outcomes in period)
```

- **Total attributable cost** includes every AWS line item the workload causes (model inference, compute, storage, retrieval, logging, data transfer, the workload's share of shared platforms) and every non-AWS cost the workload's design causes (human review, rework of escaped errors). [Chapter 3](03-ai-unit-economics.md) decomposes it.
- **Successful outcomes** are business events that meet all four constraints in [Section 1.3](#13-the-four-constraints-are-gates-not-trade-offs). [Chapter 2](02-defining-successful-outcomes.md) defines them precisely.

Two properties make CPSO the right governor.

First, **it cannot be gamed by shifting cost out of view.** Swapping to a cheaper model that sends more work to human reviewers lowers the AWS bill and raises CPSO. Turning off logging lowers the bill and, after the first incident you cannot diagnose, lowers the success count. Both show up in the metric.

Second, **it moves in the direction of value.** When volume doubles at the same efficiency, monthly spend doubles and CPSO stays flat. When a prompt change cuts output tokens by a third without hurting quality, CPSO falls. That is the signal you want leadership to watch.

## 1.3 The four constraints are gates, not trade-offs

The governing question of this book has a second half: *while meeting quality, latency, reliability, and security requirements.* Treat these as gates on the numerator's denominator. An outcome that fails any gate is not a success, no matter how cheap it was.

| Constraint | Gate question | CompanyASaaSProd example |
|---|---|---|
| Quality | Was the result correct by the business definition? | Header and line items match the supplier invoice; not reversed within 30 days. |
| Latency | Was it delivered within the service level objective? | Posted within 4 business hours (Standard plan) or 30 minutes (Priority plan). |
| Reliability | Did the system deliver it without manual recovery from a platform failure? | No dead-lettered message replayed by an operator. |
| Security | Was it produced without violating a security or privacy control? | No cross-tenant data exposure; no PII in logs outside the approved store. |

The gate framing matters in design reviews. Teams often present a cost reduction "with a small quality impact." Under CPSO, a quality impact is not a footnote to the saving; it reduces the denominator and usually adds cost (review, rework) to the numerator. The proposal must show its net effect on CPSO, and it must show that each gate still holds.

## 1.4 What CPSO is not

CPSO is not a pricing metric. What you charge a tenant ([Chapter 50](50-chargeback-and-pricing-ai-features.md)) depends on value and market, not only on cost.

CPSO is not a single number for a whole company. Each outcome type has its own CPSO: an invoice posted, a policy question answered, an exception resolved. CompanyASaaSProd tracks three. Mixing them into one blended number hides exactly the shifts you need to see.

CPSO is not a replacement for engineering metrics. Token counts, cache hit rates, GPU utilization, and p95 latency remain the levers. CPSO tells you whether pulling a lever helped.

## 1.5 Who owns the definition

The denominator is a business definition. Engineering cannot own it alone, because engineering will (without malice) choose a definition it can measure easily. Finance cannot own it alone, because finance cannot see escapes and retries. In practice:

- The **product owner** proposes the outcome definition and the gate thresholds.
- The **engineering lead** confirms each gate can be measured from telemetry and states the measurement error.
- The **FinOps lead** confirms which cost pools are attributable and how shared costs are allocated.
- A **named executive** signs the definition. Changing it later requires the same signatures, and historical CPSO must be restated, not silently redefined.

Write the definition down in one page. CompanyASaaSProd's is in [Chapter 4](04-the-running-workload-companyasaasprod.md), and the template is in [`ch02-outcomes/outcome-definition-template.md`](../ch02-outcomes/outcome-definition-template.md).

## 1.6 Worked example: CompanyASaaSProd's first baseline

CompanyASaaSProd's first CPSO calculation used only what was already available: Cost Explorer and a count of posted invoices from the application database.

**Inputs [ILLUSTRATIVE]:**

| Input | Value | Source |
|---|---|---|
| Period | 2026-11-01 to 2026-12-01 (end exclusive) | |
| AI service spend, unblended | USD 16,261.51 | Cost Explorer, Lab 1.1 |
| Invoices posted and not reversed | 1,162,480 | Application database |

**Formula 1.1 applied:**

```
Crude CPSO = 16,261.51 / 1,162,480 = USD 0.0140 per posted invoice
```

**Why this is wrong, and why you compute it anyway.** It omits human review (the AP specialists who fix failed extractions), rework from escaped errors, the shared platform, and all non-AI AWS services the pipeline uses. [Chapter 3](03-ai-unit-economics.md) shows that for CompanyASaaSProd those omitted terms are more than ten times the AI service spend. But the crude number has two uses. It gives you a starting point in the first week, before any instrumentation work. And it lets you show stakeholders, concretely, how much of the true cost is invisible to the AWS bill. Report it with its limitations attached, never alone.

## 1.7 Lab 1.1: Compute a crude CPSO baseline from Cost Explorer

**Status:** [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against a live account.

### Prerequisites

- AWS CLI v2 and Python 3.11+ with `boto3`.
- Cost Explorer enabled for the account (it is enabled from the Billing and Cost Management console; data for the current month appears within 24 hours of enablement).
- A count of successful outcomes for the same period from your application.

### Setup

```bash
git clone <your-copy-of-the-companion-repo> ai-finops-on-aws
cd ai-finops-on-aws/ch01-decision
python3 -m venv .venv && source .venv/bin/activate
pip install boto3 pytest
python3 -m pytest -q        # offline test, no AWS calls
```

### Least-privilege permissions

[`ch01-decision/iam-policy-lab-1-1.json`](../ch01-decision/iam-policy-lab-1-1.json):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadCostExplorerForBaseline",
      "Effect": "Allow",
      "Action": ["ce:GetCostAndUsage", "ce:GetDimensionValues"],
      "Resource": "*"
    }
  ]
}
```

Cost Explorer actions do not support resource-level permissions, so `Resource` is `*`. In an AWS Organization, run this from the management account or a member account that has been granted Cost Explorer access; member accounts see only their own costs.

### Execution

```bash
python3 baseline_cpso.py --start 2026-11-01 --end 2026-12-01 --outcomes 1162480
```

The script first discovers every `SERVICE` dimension value whose name contains Bedrock, SageMaker, Textract, Comprehend, or Kendra, then requests monthly unblended cost grouped by service. Discovery matters because third-party models on Amazon Bedrock are sold through AWS Marketplace and can appear as their own service names in Cost Explorer.

### Expected output [SIMULATED OUTPUT]

```
Period 2026-11-01 to 2026-12-01 (end exclusive), metric UnblendedCost
  Claude Haiku 4.5 (Amazon Bedrock Edition)                    13,817.90 USD
  Amazon SageMaker                                               2,031.11 USD
  Amazon Bedrock                                                   412.50 USD
  TOTAL AI SERVICE SPEND                                        16,261.51 USD
  Successful outcomes: 1,162,480
  Crude CPSO (AI services only): 0.0140 USD per outcome
```

Inspect the service list. If a service is missing (a vector store, for example, appears under Amazon OpenSearch Service) or present but not part of this workload, note it. [Chapter 5](05-how-aws-bills-ai.md) replaces this heuristic with usage-type rules over CUR 2.0.

### Cost exposure

Cost Explorer API requests are billed at USD 0.01 each [MEASURED, AWS Price List offer `AWSCostExplorer`, usage type `USE1-APIRequest`, 2026-12-10]. The script makes two requests plus one per additional page, typically under USD 0.05 per run. There are no resources to leave running.

### Cleanup

Nothing to delete. Detach the IAM policy from the lab principal if it was created only for this lab.

## 1.8 Verification checklist

- [ ] One outcome type is named for the workload, with a one-page definition.
- [ ] Each of the four gates (quality, latency, reliability, security) has a measurable threshold.
- [ ] Product, engineering, FinOps, and an executive sponsor have signed the definition.
- [ ] A crude CPSO baseline exists, with its period, cost metric (unblended or amortized), and source stated.
- [ ] The list of omitted cost pools (human review, rework, platform share, non-AI services) is written next to the baseline.
- [ ] The AI service list from Cost Explorer has been reviewed by someone who knows the workload.
