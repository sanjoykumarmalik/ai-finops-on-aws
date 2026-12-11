# Appendix C. Glossary

Terms as this book uses them, with the chapter that defines or first relies on each.

| Term | Definition | Chapter |
|---|---|---|
| **Activity-based allocation** | Allocating a shared cost by a measured driver of its consumption, such as requests or bytes, instead of in proportion to spend. | [44](44-allocating-shared-platform-costs.md) |
| **AI cost budget** | An AWS Budgets budget on AI spend that can block Amazon Bedrock requests at 100 percent of its amount, through an AWS-managed service control policy. | [48](48-budgets-and-guardrails-on-spend.md) |
| **Application inference profile** | A Bedrock inference profile you create and tag, so model calls through it carry cost allocation tags into CUR. | [4](04-the-running-workload-companyasaasprod.md) |
| **Approver tier** | The level of person who approves a cost decision, set by Formula 51.1 from its annual amount and whether it can be reversed. | [51](51-finops-governance-for-ai.md) |
| **Availability floor** | The minimum instance count kept for availability, whatever the queueing model says. | [35](35-autoscaling-and-scale-to-zero.md) |
| **Batch inference** | Bedrock asynchronous processing of a file of requests at a lower price, with a timeout but no completion SLA. | [28](28-batch-inference.md) |
| **Break-even** | The volume or price at which two options cost the same; above or below it one option wins. | [37](37-self-hosting-versus-bedrock-the-break-even.md) |
| **Burndown rate** | The factor by which Bedrock counts output tokens against tokens-per-minute quota for some models. | [26](26-prompt-and-output-token-budgets.md) |
| **Canary** | A small share of production traffic sent to a changed configuration, to measure quality and cost before full rollout. | [25](25-model-selection-and-routing.md) |
| **Capacity Block** | Reserved accelerated capacity for a fixed future time window, paid for in advance. | [21](21-large-scale-training-capacity.md) |
| **Chargeback** | Billing internal or external customers for the cost they cause, as opposed to only showing it (showback). | [50](50-chargeback-and-pricing-ai-features.md) |
| **CompanyASaaSProd** | The book's fictional multi-tenant accounts-payable invoice processing SaaS, used in every chapter. | [4](04-the-running-workload-companyasaasprod.md) |
| **Cost Anomaly Detection** | The AWS Cost Management feature that learns spend patterns and alerts on deviations, with a delay of about a day. | [47](47-anomaly-detection.md) |
| **Cost Category** | An AWS rule set that maps accounts, tags and services to business groupings, which appear in CUR and Cost Explorer. | [13](13-cost-categories-and-split-cost-allocation.md) |
| **Cost ledger** | CompanyASaaSProd's table that joins hourly bill cost to per-request telemetry, so every request has a cost. | [12](12-joining-telemetry-to-the-bill.md) |
| **Cost per successful outcome (CPSO)** | Total cost of a feature, including human review, rework and exception handling, divided by the number of successful business outcomes. | [1](01-the-one-decision.md) |
| **CUR 2.0** | The Cost and Usage Report delivered through AWS Data Exports with a fixed schema and map columns for tags and product attributes. | [7](07-cur2-data-exports-athena.md) |
| **Decision log** | The record of cost decisions with their expected effect, later checked against what happened (Query 51.1). | [46](46-forecasting-ai-spend.md) |
| **Erlang C** | The queueing formula used to find how many servers keep waiting time under a target at a given arrival rate. | [35](35-autoscaling-and-scale-to-zero.md) |
| **Escape** | An extraction error that passes review and reaches the customer's ERP, costing rework. | [17](17-data-quality-as-a-cost-lever.md) |
| **Exception handling** | Human work on invoices the system cannot post, the largest single line of CompanyASaaSProd's cost. | [50](50-chargeback-and-pricing-ai-features.md) |
| **Field decision** | The one decision a chapter helps the reader make, stated at the chapter's start and answered in its decision section. | [1](01-the-one-decision.md) |
| **Floor** | The lowest price per outcome that still meets the target gross margin. | [50](50-chargeback-and-pricing-ai-features.md) |
| **Guardrail** | A Bedrock Guardrails policy that screens prompts or responses, priced per text unit of 1,000 characters per policy. | [30](30-guardrails-security-controls-and-their-cost.md) |
| **Idle cost** | The cost of capacity paid for and not used, which CompanyASaaSProd assigns to the platform rather than to features. | [13](13-cost-categories-and-split-cost-allocation.md) |
| **Inference component** | A SageMaker AI hosting unit that packs several models onto one endpoint's instances with reserved cores and memory. | [32](32-multi-tenant-hosting-with-inference-components.md) |
| **Inference profile** | A Bedrock resource that routes model calls, within or across Regions; its ARN appears in CUR as the resource ID. | [10](10-attributing-bedrock-usage.md) |
| **Invocation log** | Bedrock's per-request log of caller, model, token counts and request metadata, delivered to CloudWatch Logs or S3. | [10](10-attributing-bedrock-usage.md) |
| **Loop storm** | An agent that repeats tool calls without progress, multiplying token cost until a cap or detector stops it. | [42](42-controlling-agent-loops.md) |
| **MAPE** | Mean absolute percentage error, the forecast accuracy measure used to compare forecasting methods. | [46](46-forecasting-ai-spend.md) |
| **Multi-model endpoint** | A SageMaker AI endpoint that loads many models on demand from S3 onto shared instances. | [32](32-multi-tenant-hosting-with-inference-components.md) |
| **Platform share** | The per-invoice allocation of shared platform cost, USD 0.00052 for CompanyASaaSProd after driver-based allocation. | [44](44-allocating-shared-platform-costs.md) |
| **Postmortem** | The record that ends a cost incident, with its excess cost, cause and the detector, limit or checklist it changed. | [55](55-the-cost-anomaly-runbook.md) |
| **Prompt caching** | Bedrock reuse of a repeated prompt prefix, with cache writes and cheaper cache reads, for a limited time to live. | [27](27-prompt-caching.md) |
| **Provisioned Throughput** | Bedrock capacity bought by model unit for a term, billed by the hour whether used or not. | [24](24-bedrock-pricing-modes-and-service-tiers.md) |
| **Reversible decision** | A cost decision that can be undone within a billing period at small cost, which an owner can approve alone. | [51](51-finops-governance-for-ai.md) |
| **Rework** | The cost of correcting an escaped error after posting, USD 30 per escape for CompanyASaaSProd. | [50](50-chargeback-and-pricing-ai-features.md) |
| **Routing policy** | The rule that sends each request class to a model and escalates failures, such as CompanyASaaSProd's policy D. | [25](25-model-selection-and-routing.md) |
| **Savings Plan** | A one- or three-year commitment to spend per hour on compute in return for lower rates. | [36](36-commitments-for-ai-compute.md) |
| **Scale to zero** | Removing all copies or instances when idle, so the first request waits for or fails on capacity. | [35](35-autoscaling-and-scale-to-zero.md) |
| **Service control policy (SCP)** | An AWS Organizations policy that sets the maximum permissions of accounts, used here to block unapproved models and purchases. | [8](08-account-structure.md) |
| **Severity** | The incident level set by an anomaly's projected 24-hour loss (Formula 55.1). | [55](55-the-cost-anomaly-runbook.md) |
| **Showback** | Reporting cost to the people who cause it, without billing them. | [49](49-showback.md) |
| **Split cost allocation data** | CUR data that divides shared EC2 instance cost among the containers that ran on it. | [13](13-cost-categories-and-split-cost-allocation.md) |
| **Tenant cost statement** | A per-tenant report of cost by feature that reconciles to the bill, with an unattributed line. | [45](45-tenant-level-attribution-and-the-tenant-cost-statement.md) |
| **Token alarm** | A CloudWatch alarm on Bedrock token metrics, the fastest of the book's anomaly detectors. | [47](47-anomaly-detection.md) |
| **Unattributed cost** | Bill cost that cannot be assigned to a request, feature or tenant, kept as its own line and alarmed above 1 percent. | [12](12-joining-telemetry-to-the-bill.md) |
| **Unit cost** | Cost divided by a unit of work, such as an invoice, a thousand answers or a task. | [1](01-the-one-decision.md) |
| **Workflow-then-agent** | Handling a request with a fixed workflow first and calling an agent only for what the workflow cannot resolve. | [41](41-the-cost-anatomy-of-agents.md) |
