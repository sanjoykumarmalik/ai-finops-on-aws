# Annotated Table of Contents

Each entry gives the chapter's **field decision** (the question a practitioner must answer), its contribution to the CompanyASaaSProd thread, and the companion-repository directory.

## Part I: The Decision and Its Economics

**[Chapter 1. The One Decision: Cost per Successful Outcome](01-the-one-decision.md)**

Why cost per token, cost per GPU hour, and total monthly spend each mislead on their own, and why cost per successful outcome (CPSO) is the governing metric. Introduces the four constraints (quality, latency, reliability, security) as hard gates, not trade-offs. *Field decision:* Which business outcome will we count as the denominator of our AI unit cost, and who signs off on its definition? *CompanyASaaSProd:* the first CPSO baseline from Cost Explorer. [`ch01-decision/`](../ch01-decision/)

**[Chapter 2. Defining a Successful Business Outcome](02-defining-successful-outcomes.md)**

Turning "it works" into a countable event with a timestamp, a tenant, and an owner. Quality, latency, reliability, and security service level objectives (SLOs), and how to emit them as low-cost CloudWatch metrics. *Field decision:* What exactly is a success, a failure, and an escape for this workload, and where is each one recorded so that it can be counted per tenant, per model, and per period? *CompanyASaaSProd:* the successful-invoice-outcome event and its Embedded Metric Format (EMF) record. [`ch02-outcomes/`](../ch02-outcomes/)

**[Chapter 3. AI Unit Economics: Formulas, Units, and the Cheaper-Model Trap](03-ai-unit-economics.md)**

The CPSO formula and its components: model cost, retries, human review, rework from escaped errors, platform share. Break-even analysis for model swaps. The worked case in which a model with 3 percent of the token cost raises CPSO by more than 100 percent. *Field decision:* Is a proposed model or architecture change cheaper per *successful outcome*, not just per call, and what quality change would erase the saving? [`ch03-unit-economics/`](../ch03-unit-economics/)

**[Chapter 4. The Running Workload: CompanyASaaSProd](04-the-running-workload-companyasaasprod.md)**

The reference architecture, tenants, transactions, volumes, and assumptions used in every later chapter. Attribution keys designed in from the first request. *Field decision:* Which identifiers must travel with every request so that cost can be attributed to a tenant, a feature, and an outcome later, and which AWS mechanism carries each one? [`ch04-companyasaasprod/`](../ch04-companyasaasprod/)

**[Chapter 5. How AWS Bills AI Workloads](05-how-aws-bills-ai.md)**

The anatomy of AI line items: Amazon Bedrock first-party and AWS Marketplace model charges, service tiers, cross-Region inference, SageMaker AI instance-hours, EC2 accelerators, storage, logging, and data transfer. How to read usage types. *Field decision:* Which line items belong to our AI workload, how do we recognize them in the Cost and Usage Report, and which ones are we missing? [`ch05-aws-billing/`](../ch05-aws-billing/)

**[Chapter 6. Pricing Data You Can Reproduce](06-pricing-data-you-can-reproduce.md)**

Using the AWS Price List Bulk API and Query API to snapshot prices with a date, a Region, and a version, so that every estimate is reproducible and diff-able. *Field decision:* Where do the prices in our estimates come from, how do we prove which version we used, and how do we find out when they change? [`ch06-pricing-data/`](../ch06-pricing-data/)

## Part II: Cost Data Foundations

**[Chapter 7. CUR 2.0 with AWS Data Exports and Amazon Athena](07-cur2-data-exports-athena.md)**

Creating a CUR 2.0 export with resource IDs, split cost allocation data, and caller identity (IAM principal) data; querying it with Athena; controlling Athena scan cost with partitions and Parquet. *Field decision:* Which CUR 2.0 export configuration gives us AI attribution at the grain we need, at a query cost we can afford to run every day? [`ch07-cur2-athena/`](../ch07-cur2-athena/)

**[Chapter 8. Account Structure for AI Workloads](08-account-structure.md)**

AWS Organizations layouts for shared AI platforms, sandbox accounts, and tenant-isolated accounts, and their effect on attribution, quotas, and blast radius. *Field decision:* Do we separate AI workloads by environment, by tenant tier, or by team, and what does each choice do to attribution, quotas, and blast radius? [`ch08-accounts/`](../ch08-accounts/)

**[Chapter 9. Tagging Strategy and Cost Allocation Tags for AI](09-tagging-strategy.md)**

A minimal, enforceable tag schema; tag policies and service control policies (SCPs); the difference between resource tags, account tags, cost categories, and IAM principal tags in CUR 2.0. *Field decision:* Which tag keys are mandatory on AI resources and principals, how are they enforced, and what do we do with cost that cannot be tagged? [`ch09-tagging/`](../ch09-tagging/)

**[Chapter 10. Attributing Amazon Bedrock Usage](10-attributing-bedrock-usage.md)**

Five mechanisms compared: accounts, application inference profiles (resource tags), IAM principal cost allocation with session tags (CUR 2.0 and Cost Explorer), Bedrock Projects, and request metadata (invocation logs only). When to use which, and how they combine. *Field decision:* At what granularity do we need Amazon Bedrock attribution (account, feature, plan, tenant, request), and which mechanism delivers it at acceptable operational cost? [`ch10-bedrock-attribution/`](../ch10-bedrock-attribution/)

**[Chapter 11. Application Telemetry with Tenant Context](11-application-telemetry.md)**

Propagating tenant, feature, and outcome identifiers with OpenTelemetry and AWS X-Ray; token usage from the Converse API response; cardinality and cost of CloudWatch metrics versus logs. *Field decision:* Which identifiers become metric dimensions, and which stay in logs and traces? [`ch11-telemetry/`](../ch11-telemetry/)

**[Chapter 12. Joining Telemetry to the Bill: The Transaction Cost Ledger](12-joining-telemetry-to-the-bill.md)**

Reconciling per-request token counts from invocation logs with hourly CUR line items at the model and usage-type level, and distributing the residual. The core join of the book. *Field decision:* How much unexplained difference between telemetry and the bill do we accept, and where does the unexplained cost go? [`ch12-cost-ledger/`](../ch12-cost-ledger/)

**[Chapter 13. Cost Categories and Split Cost Allocation Data](13-cost-categories-and-split-cost-allocation.md)**

Using AWS Cost Categories for business mappings and split cost allocation data for shared Amazon EKS and Amazon ECS clusters, including GPU workloads. *Field decision:* Which shared costs can AWS split for us, and which must we split ourselves? [`ch13-cost-categories/`](../ch13-cost-categories/)

## Part III: Data Preparation

**[Chapter 14. The Cost of Document Ingestion and Processing](14-document-ingestion-and-processing.md)**

OCR, parsing, and enrichment costs per page and per document; Amazon Textract versus model-based extraction; caching intermediate results. *Field decision:* Which pages need OCR, which can skip it, and which tool should turn a page into something a model can use? Replaces the CompanyASaaSProd document-processing placeholder with verified pricing. [`ch14-ingestion/`](../ch14-ingestion/)

**[Chapter 15. Storage Tiers and Lifecycle for AI Data](15-storage-tiers-and-lifecycle.md)**

Amazon S3 storage classes, Intelligent-Tiering, lifecycle rules, and the hidden cost of keeping every prompt, response, and embedding forever. *Field decision:* What is our retention schedule for raw documents, intermediate results, invocation logs, and vectors, and which storage class does each spend its life in? [`ch15-storage/`](../ch15-storage/)

**[Chapter 16. Embedding Pipeline Economics](16-embedding-pipeline-economics.md)**

Embedding cost per document, re-embedding on model change, batch versus on-demand embedding, dimension and quantization choices. *Field decision:* When does re-embedding pay for itself, and which embedding choices (model, mode, dimensions, type) are cost decisions at all? [`ch16-embeddings/`](../ch16-embeddings/)

**[Chapter 17. Data Quality as a Cost Lever](17-data-quality-as-a-cost-lever.md)**

Deduplication, filtering, and normalization before tokens are spent; measuring the token cost of bad data. *Field decision:* Which data-cleaning steps have a positive return on token spend? [`ch17-data-quality/`](../ch17-data-quality/)

## Part IV: Model Training and Fine-Tuning

**[Chapter 18. Prompt, Retrieve, Fine-Tune, or Train](18-prompt-retrieve-fine-tune-or-train.md)**

The customization ladder as an investment: up-front cost, recurring cost, quality lift, NPV, payback, break-even volume and break-even quality. *Field decision:* Which rung of the customization ladder should this workload stand on, and how much volume must it have before the next rung pays back? [`ch18-customization-decision/`](../ch18-customization-decision/)

**[Chapter 19. Amazon Bedrock Model Customization Costs](19-bedrock-model-customization-costs.md)**

Fine-tuning and reinforcement fine-tuning of Amazon Nova on Bedrock: training charges, custom-model storage, on-demand custom-model deployment, dataset rules, cost caps and tagging. *Field decision:* What will a managed fine-tuning program cost over its life, and which controls keep each training run, stored model and deployment accountable? [`ch19-bedrock-customization/`](../ch19-bedrock-customization/)

**[Chapter 20. SageMaker AI Training Jobs](20-sagemaker-ai-training-jobs.md)**

Pricing finished jobs from DescribeTrainingJob, Managed Spot Training, checkpointing, warm pools, and when Spot-safety is worth the engineering. *Field decision:* For each training job, should it run on Spot, with checkpoints, in a warm pool, or plain on-demand, and when is the engineering to make it Spot-safe worth paying for? [`ch20-sagemaker-training/`](../ch20-sagemaker-training/)

**[Chapter 21. Large-Scale Training Capacity](21-large-scale-training-capacity.md)**

SageMaker HyperPod, training plans, and EC2 Capacity Blocks for ML; run-length uncertainty and the newsvendor rule for reservation length. *Field decision:* For a multi-node training run, should you buy reserved capacity (an EC2 Capacity Block or a SageMaker training plan), run a HyperPod cluster, or take on-demand, and how long should the reservation be? [`ch21-training-capacity/`](../ch21-training-capacity/)

**[Chapter 22. The Cost of Experimentation and Evaluation](22-cost-of-experimentation-and-evaluation.md)**

Sample size from the question, paired designs, gold-label cost, an evaluation cap per decision, experiment tags and budgets. *Field decision:* How many examples does an evaluation need to answer its question, what does one run cost, and which questions are too expensive to answer offline? [`ch22-experimentation/`](../ch22-experimentation/)

**[Chapter 23. Measuring Training Return on Investment](23-measuring-training-roi.md)**

Realized ROI by model version from the CPSO ledger, the retrain interval and a measured retrain trigger, and canary exposure. *Field decision:* Did the model version you shipped earn back what it cost, and when should you pay to retrain it? [`ch23-training-roi/`](../ch23-training-roi/)

## Part V: Amazon Bedrock Inference

**[Chapter 24. Bedrock Pricing Modes and Service Tiers](24-bedrock-pricing-modes-and-service-tiers.md)**

On-demand Standard, Flex, and Priority tiers; batch inference; the Reserved tier as insurance rather than a discount; Provisioned Throughput; tier controls with IAM. *Field decision:* Which tier fits each request class? [`ch24-bedrock-tiers/`](../ch24-bedrock-tiers/)

**[Chapter 25. Model Selection and Routing](25-model-selection-and-routing.md)**

Model cascades, routing by task difficulty, and Bedrock intelligent prompt routing; measuring routing with CPSO, not average token price. *Field decision:* Which requests go to which model, and how do we prove the router saves money? [`ch25-model-routing/`](../ch25-model-routing/)

**[Chapter 26. Prompt and Output Token Budgets](26-prompt-and-output-token-budgets.md)**

Where prompt and output tokens go, structured output, maxTokens and on-demand quota, thinking tokens and effort, and tokenizer differences measured with CountTokens. *Field decision:* What is the token budget per transaction type? [`ch26-token-budgets/`](../ch26-token-budgets/)

**[Chapter 27. Prompt Caching](27-prompt-caching.md)**

Cache read and write pricing, cache hit measurement, and designing prompts for cache reuse across tenants without leaking data. *Field decision:* Which prompt prefixes should be cached, and is the cache-write premium recovered? [`ch27-prompt-caching/`](../ch27-prompt-caching/)

**[Chapter 28. Batch Inference](28-batch-inference.md)**

Bedrock batch inference economics and operations: job sizing, latency tolerance, and failure handling. *Field decision:* Which workloads tolerate batch latency for a lower price? [`ch28-batch-inference/`](../ch28-batch-inference/)

**[Chapter 29. Cross-Region Inference and Region Economics](29-cross-region-inference-and-region-economics.md)**

Geographic and global cross-Region inference profiles, their price differences, data residency, and quota effects. *Field decision:* In-Region, geographic, or global routing for each tenant? [`ch29-cross-region/`](../ch29-cross-region/)

**[Chapter 30. Guardrails, Security Controls, and Their Cost](30-guardrails-security-controls-and-their-cost.md)**

Amazon Bedrock Guardrails pricing by policy type, where to apply guardrails, and the cost of security failures. *Field decision:* Which guardrail policies run on which requests? [`ch30-guardrails/`](../ch30-guardrails/)

## Part VI: Amazon SageMaker AI and GPU Utilization

**[Chapter 31. SageMaker AI Inference Options](31-sagemaker-ai-inference-options.md)**

Real-time, serverless, asynchronous, and batch transform: cost curves by traffic shape. *Field decision:* Which hosting option matches our traffic pattern? [`ch31-sagemaker-inference/`](../ch31-sagemaker-inference/)

**[Chapter 32. Multi-Tenant Hosting with Inference Components](32-multi-tenant-hosting-with-inference-components.md)**

Inference components and multi-model endpoints; packing models onto shared instances; attributing a shared endpoint to tenants. *Field decision:* Dedicated or shared endpoints per tenant tier? [`ch32-inference-components/`](../ch32-inference-components/)

**[Chapter 33. Measuring GPU Utilization](33-measuring-gpu-utilization.md)**

GPU, memory, and tensor-core utilization; CloudWatch and NVIDIA DCGM metrics; why 90 percent "utilization" can still be waste. *Field decision:* Which utilization metric do we manage to? [`ch33-gpu-utilization/`](../ch33-gpu-utilization/)

**[Chapter 34. Right-Sizing Accelerated Instances](34-right-sizing-accelerated-instances.md)**

GPU and AWS Inferentia instance families; host vCPU and memory as the hidden constraint; availability with one instance lost; cost per successful outcome by instance type. *Field decision:* Which instance gives the lowest CPSO at our latency SLO? [`ch34-right-sizing/`](../ch34-right-sizing/)

**[Chapter 35. Autoscaling and Scale to Zero](35-autoscaling-and-scale-to-zero.md)**

Scaling policies, scale-to-zero for inference components, cold-start cost, and the latency SLO. *Field decision:* What minimum capacity does our SLO actually require? [`ch35-autoscaling/`](../ch35-autoscaling/)

**[Chapter 36. Commitments for AI Compute](36-commitments-for-ai-compute.md)**

Machine Learning Savings Plans for SageMaker AI, Compute Savings Plans, On-Demand Capacity Reservations, and Capacity Blocks; commitment coverage and utilization risk. *Field decision:* How much of our AI compute should be committed? [`ch36-commitments/`](../ch36-commitments/)

**[Chapter 37. Self-Hosting versus Bedrock: The Break-Even](37-self-hosting-versus-bedrock-the-break-even.md)**

Fully loaded self-hosting cost (instances, engineering, idle, operations) versus per-token pricing. *Field decision:* At what volume does self-hosting this model beat Bedrock on CPSO? [`ch37-self-host-breakeven/`](../ch37-self-host-breakeven/)

## Part VII: RAG and Agentic Workflows

**[Chapter 38. The Cost Anatomy of RAG](38-the-cost-anatomy-of-rag.md)**

Embedding, storage, retrieval, reranking, and generation costs per answered question; the CompanyASaaSProd AP policy assistant. *Field decision:* Which RAG stage dominates our cost per answered question? [`ch38-rag-anatomy/`](../ch38-rag-anatomy/)

**[Chapter 39. Vector Store Economics](39-vector-store-economics.md)**

Amazon OpenSearch Serverless, Amazon S3 Vectors, Amazon Aurora PostgreSQL with pgvector, and Bedrock Knowledge Bases: fixed versus variable cost. *Field decision:* Which vector store minimizes cost at our corpus size and query rate? [`ch39-vector-stores/`](../ch39-vector-stores/)

**[Chapter 40. Retrieval Quality versus Cost](40-retrieval-quality-versus-cost.md)**

Chunk size, top-k, reranking, and context length; measuring answer quality per dollar. *Field decision:* What is the smallest context that meets our answer-quality SLO? [`ch40-retrieval-tuning/`](../ch40-retrieval-tuning/)

**[Chapter 41. The Cost Anatomy of Agents](41-the-cost-anatomy-of-agents.md)**

Multi-step reasoning, tool calls, memory, and runtime charges; Amazon Bedrock AgentCore cost components; the CompanyASaaSProd exception-resolution agent. *Field decision:* Which tasks justify an agent rather than a fixed workflow? [`ch41-agent-anatomy/`](../ch41-agent-anatomy/)

**[Chapter 42. Controlling Agent Loops](42-controlling-agent-loops.md)**

Step budgets, token budgets, tool-call quotas, and loop detection; cost per resolved exception. *Field decision:* What is the maximum spend an agent may incur on one task? [`ch42-agent-controls/`](../ch42-agent-controls/)

**[Chapter 43. Evaluation Economics](43-evaluation-economics.md)**

LLM-as-a-judge, human evaluation, and Amazon Bedrock evaluation jobs; sampling strategies that keep evaluation affordable. *Field decision:* How much of production traffic do we evaluate, and with what? [`ch43-evaluation/`](../ch43-evaluation/)

## Part VIII: Multi-Tenant Attribution and Financial Operations

**[Chapter 44. Allocating Shared Platform Costs](44-allocating-shared-platform-costs.md)**

Proportional, fixed, tiered, and activity-based allocation of shared platform costs (logging, vector stores, gateways, observability). Derives CompanyASaaSProd's platform-share placeholder. *Field decision:* Which allocation method is fair, explainable, and cheap to compute? [`ch44-shared-allocation/`](../ch44-shared-allocation/)

**[Chapter 45. Tenant-Level Attribution and the Tenant Cost Statement](45-tenant-level-attribution-and-the-tenant-cost-statement.md)**

Producing a monthly cost statement per tenant from the cost ledger, including reconciliation to the AWS invoice. *Field decision:* What level of tenant attribution accuracy do we commit to? [`ch45-tenant-attribution/`](../ch45-tenant-attribution/)

**[Chapter 46. Forecasting AI Spend](46-forecasting-ai-spend.md)**

Driver-based forecasting from business volumes and CPSO; AWS Cost Explorer forecasts; forecast error tracking. *Field decision:* Which drivers predict our AI spend best? [`ch46-forecasting/`](../ch46-forecasting/)

**[Chapter 47. Anomaly Detection](47-anomaly-detection.md)**

AWS Cost Anomaly Detection monitors, custom token-rate anomalies from CloudWatch, and per-tenant anomaly detection. *Field decision:* Which anomalies must be caught within an hour, and which can wait a day? [`ch47-anomaly-detection/`](../ch47-anomaly-detection/)

**[Chapter 48. Budgets and Guardrails on Spend](48-budgets-and-guardrails-on-spend.md)**

AWS Budgets and budget actions, service quotas as spend limits, and per-tenant token quotas in the application. *Field decision:* Which limits stop spend automatically, and which only alert? [`ch48-budgets/`](../ch48-budgets/)

**[Chapter 49. Showback](49-showback.md)**

Reports that change engineering behavior: per-team and per-feature CPSO dashboards with Amazon QuickSight. *Field decision:* What do we show to whom, and how often? [`ch49-showback/`](../ch49-showback/)

**[Chapter 50. Chargeback and Pricing AI Features](50-chargeback-and-pricing-ai-features.md)**

Internal chargeback models, external pricing for AI features, and gross margin per tenant. *Field decision:* Do we charge per seat, per outcome, or per token, and what margin do we need? [`ch50-chargeback/`](../ch50-chargeback/)

**[Chapter 51. FinOps Governance for AI](51-finops-governance-for-ai.md)**

Model approval, policy as code, SCPs for model access, review cadences, and decision rights. *Field decision:* Who can approve a new model or a capacity commitment? [`ch51-governance/`](../ch51-governance/)

**[Chapter 52. Security and Compliance Costs](52-security-and-compliance-costs.md)**

The cost of logging, retention, encryption, data residency, and PII handling; avoiding sensitive data in attribution metadata. *Field decision:* Which security controls are non-negotiable, and how are they funded? [`ch52-security-cost/`](../ch52-security-cost/)

## Part IX: Operating Model

**[Chapter 53. The 30/60/90-Day Adoption Playbook](53-the-30-60-90-day-adoption-playbook.md)**

A sequenced plan from first CPSO baseline to tenant chargeback, with owners, deliverables, and exit criteria. *Field decision:* In what order do we do the work, and what must be true at day 30, 60 and 90? [`ch53-playbook/`](../ch53-playbook/)

**[Chapter 54. The Unit-Economics Worksheet](54-the-unit-economics-worksheet.md)**

Every formula in the book in one place, with a spreadsheet and Python implementation, filled in for CompanyASaaSProd. *Field decision:* What does one successful outcome cost us, line by line, and which line moves it most? [`ch54-worksheet/`](../ch54-worksheet/)

**[Chapter 55. The Cost Anomaly Runbook](55-the-cost-anomaly-runbook.md)**

Detect, triage, contain, attribute, fix, and learn: a step-by-step runbook with queries and commands for the most common AI cost anomalies. *Field decision:* When an AI cost alert fires, what does on call do, in what order, and when is it over? [`ch55-anomaly-runbook/`](../ch55-anomaly-runbook/)

## Back Matter

**[Appendix A. IAM Policy Reference for All Labs](56-appendix-a-iam-policy-reference.md)**

Every lab's least-privilege policy, statement by statement, checked against the AWS Service Authorization Reference. [`appendices/`](../appendices/)

**[Appendix B. CUR 2.0 Column Reference for AI Workloads](57-appendix-b-cur2-column-reference.md)**

Every CUR 2.0 column and map key the book's queries use, with its meaning, the export setting it needs, and the queries that read it. [`appendices/`](../appendices/)

**[Appendix C. Glossary](58-appendix-c-glossary.md)**

Terms as this book uses them, with the chapter that defines each. [`appendices/`](../appendices/)

**[Acronyms and Abbreviations](59-acronyms-and-abbreviations.md)**

Every acronym used three or more times in the chapters, expanded. [`back-matter/`](../back-matter/)

**[Index](60-index.md)**

Terms and AWS services, located by section number for conversion to page numbers at proofs. [`back-matter/`](../back-matter/)

**[About the Author](61-about-the-author.md)**

Placeholder for the author to complete.
