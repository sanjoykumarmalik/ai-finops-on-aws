# AI FinOps on AWS

* A Practical Guide to Measuring, Forecasting, and Optimizing AI Costs*. 

<p align="center"><img src="book/images/cover.jpg" width="1600" height="2560" alt="AI FinOps on AWS by Sanjoy Kumar Malik"></p>

**Read the book:** the full text is in [book/](book/README.md), one Markdown file per chapter, with a linked table of contents.

**Repository:** https://github.com/sanjoykumarmalik/ai-finops-on-aws

## Status labels

Every file states one of these in its header:

| Label | Meaning |
|:---|:---|
| [TESTED-OFFLINE] | Executed by the author without an AWS account (unit tests, botocore Stubber, DuckDB, cfn-lint, public Price List API). |
| [UNTESTED] | Checked against AWS API references and the botocore service model, not run against a live account for this edition. Read before running. |
| [SIMULATED OUTPUT] | Example output written to show shape; your values will differ. |
| [ILLUSTRATIVE] | Assumed values for the fictional CompanyASaaSProd workload. Replace with your measurements. |

---

<p align="center"><a href="https://sanjoykumarmalik.substack.com/subscribe" target="_blank"><img src="https://raw.githubusercontent.com/sanjoykumarmalik/the-boardroom-ai-handbook/main/book/images/subscribe-to-substack.png" width="418" alt="Agentic AI Engineering"/></a></p>
<p align="center"><a href="https://sanjoykumarmalik.substack.com/subscribe" target="_blank">Subscribe to Agentic AI Engineering Publication</a></p>

---

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./run_offline_checks.sh                     # 313 tests, lint, syntax checks; no AWS account needed
python3 ch03-unit-economics/cpso_calculator.py
```

## Layout

| Path | Chapter | What it contains |
|:---|:---|:---|
| `common/companyasaasprod_assumptions.yaml` | 4 | The running workload: tenants, volumes, quality profile. All [ILLUSTRATIVE]. |
| `common/pricing/prices-us-east-1-2026-12-10.json` | 6 | Price snapshot used by every calculator [MEASURED]. |
| `common/pricing_lookup.py` | 6 | Normalizes Price List units to USD per unit. |
| `ch01-decision/` | 1 | Lab 1.1 crude CPSO baseline from Cost Explorer. |
| `ch02-outcomes/` | 2 | Outcome definition template, EMF emitter, Lab 2.1 CloudFormation. |
| `ch03-unit-economics/` | 3 | CPSO calculator (Lab 3.1), live token measurement (Lab 3.2). |
| `ch04-companyasaasprod/` | 4 | Attribution foundation stack, invocation logging, gateway call (Lab 4.1). |
| `ch05-aws-billing/` | 5 | Athena SQL for classifying AI line items in CUR 2.0 (Lab 5.1). |
| `ch06-pricing-data/` | 6 | Price snapshot, diff, Query API, price-change notifications (Labs 6.1 to 6.3). |
| `common/pricing/observability-us-east-1-2026-12-10.json` | 11 | CloudWatch and X-Ray price rows [MEASURED]. |
| `common/pricing/ec2-us-east-1-2026-12-10.json` | 13 | EC2 On-Demand rows for g6 and m7i [MEASURED]. |
| `common/pricing/batch3-us-east-1-2026-12-10.json` | 14 to 23 | Textract, Bedrock Data Automation, embeddings, Nova customization, S3 and S3 Vectors, Glacier Deep Archive, Lambda, SageMaker Train and Cluster, EC2 GPU rows [MEASURED]. |
| `common/tiered_prices.py` | 14 | Applies monthly volume tiers to the `batch3` and `batch4` snapshots. |
| `common/pricing/batch4-us-east-1-2026-12-10.json` | 24 to 30 | Bedrock tiers (Standard, Global, Flex, Priority, Batch, Reserved), Provisioned Throughput, Claude Haiku 4.5/5.5, Sonnet 4.5/5.5, Opus 5.5, Nova, cache, prompt routing and Guardrails rows [MEASURED]. Built by `ch24-bedrock-tiers/snapshot_batch4.py`. |
| `common/companyasaasprod_traffic.py` | 24 | CompanyASaaSProd request classes (latency tolerance, residency, window) and the 730-hour traffic shape. |
| `common/pricing/batch5-us-east-1-2026-12-10.json` | 31 to 37 | SageMaker AI hosting, async, serverless, batch transform and data rows; EC2 g6/g6e/g5/inf2/c7i/m7i rows with vCPU, memory and GPU attributes; Machine Learning, Compute and EC2 Instance Savings Plans rates; Bedrock gpt-oss rows [MEASURED]. Built by `ch31-sagemaker-inference/snapshot_batch5.py`, then `ch37-self-host-breakeven/snapshot_bedrock_oss.py`. |
| `common/companyasaasprod_ml.py` | 31 | CompanyASaaSProd's self-hosted model services (GL classifier, reranker) with sizes, payloads, latencies and SLOs. |
| `common/pricing/batch6-us-east-1-2026-12-10.json` | 38 to 43 | AgentCore (Runtime v1/v2, Gateway, Memory, Evaluations, Knowledge-Base, tools, Policy), S3 Vectors, OpenSearch Serverless OCU and storage, Aurora PostgreSQL Serverless v2, Titan Text Embeddings V2, Rerank 3.5, Step Functions state transitions [MEASURED]. Built by `ch38-rag-anatomy/snapshot_batch6.py`. |
| `common/companyasaasprod_rag.py` | 38 | CompanyASaaSProd's policy assistant and corpus profile (questions, chunking, top-k, answer sizes). |
| `common/companyasaasprod_agent.py` | 41 | CompanyASaaSProd's exception categories, workflow and agent rates, per-turn sizes, heavy-tailed step distribution. |
| `common/pricing/batch7-us-east-1-2026-12-10.json` | 44 to 52 | Fargate, ALB, VPC endpoints, NAT gateway, CloudWatch alarms, metrics, logs and requests, Cost Explorer API, Quick Sight readers, authors and SPICE, KMS, CloudTrail data events, Comprehend PII [MEASURED]. Built by `ch44-shared-allocation/snapshot_batch7.py`. |
| `common/companyasaasprod_platform.py` | 44 | CompanyASaaSProd's shared platform resources, activity drivers per feature, direct feature costs, tenant shares and outcomes. |
| `common/synthetic_companyasaasprod.py`, `common/sqltest.py` | 7 | Simulated CUR, invocation logs and outcomes; DuckDB runner for the book's Athena SQL. |
| `ch07-cur2-athena/` | 7 | CUR 2.0 export (CloudFormation), Athena queries, query-statement builder (Lab 7.1). |
| `ch08-accounts/` | 8 | AI sandbox guardrail SCP, Bedrock quota headroom (Lab 8.1). |
| `ch09-tagging/` | 9 | Tag-enforcement SCP, tag activation and backfill, coverage SQL (Lab 9.1). |
| `ch10-bedrock-attribution/` | 10 | Tenant application inference profiles, Cost Explorer AI spend, mechanism coverage SQL (Lab 10.1). |
| `ch11-telemetry/` | 11 | OpenTelemetry GenAI span + EMF + request metadata (Lab 11.1), cardinality cost model, dashboard stack (Lab 11.2). |
| `ch12-cost-ledger/` | 12 | Transaction cost ledger: invocation-log table, ledger views, reconciliation, tenant CPSO (Lab 12.1). |
| `ch13-cost-categories/` | 13 | Cost categories as code, split charge recomputation, EKS GPU split model (Labs 13.1, 13.2). |
| `ch14-ingestion/` | 14 | Page router (text layer vs OCR), content-hash cache, Textract cost options, verified OCR cost per invoice (Lab 14.1). |
| `ch15-storage/` | 15 | 84-month storage lifecycle simulator, bucket inventory from CloudWatch, raw-document lifecycle stack (Lab 15.1). |
| `ch16-embeddings/` | 16 | Embedding and re-embedding economics, chunking and batch embedding job (Lab 16.1). |
| `ch17-data-quality/` | 17 | Cleaning steps (normalize, strip, non-invoice filter, text-layer check, MinHash), ROI per step, token-waste SQL (Lab 17.1). |
| `ch18-customization-decision/` | 18 | Prompt / retrieve / fine-tune / train investment model (NPV, payback, V*, FP*), prompt-cache SQL (Lab 18.1). |
| `ch19-bedrock-customization/` | 19 | Nova customization lifecycle cost, dataset builder, capped and tagged customization job, lifecycle SQL (Lab 19.1). |
| `ch20-sagemaker-training/` | 20 | Job cost from DescribeTrainingJob, Spot and warm-pool planner, Spot GL retrain, training SQL (Lab 20.1). |
| `ch21-training-capacity/` | 21 | Capacity Block length (newsvendor), HyperPod comparison, offering search with dry-run purchase (Lab 21.1). |
| `ch22-experimentation/` | 22 | Evaluation sample size and cost, evaluation cap, experiment spend SQL, experiment budget stack (Lab 22.1). |
| `ch23-training-roi/` | 23 | Realized ROI, retrain interval and trigger, canary exposure, CPSO by model version SQL (Lab 23.1). |
| `ch24-bedrock-tiers/` | 24 | Tier planner per request class, Reserved break-even, service-tier metrics, priority-tier SCP, spend-by-mode SQL (Lab 24.1). |
| `ch25-model-routing/` | 25 | Routing policies priced by CPSO, quality tolerance and router-fee formulas, segment router with escalation, CPSO-by-route SQL (Lab 25.1). |
| `ch26-token-budgets/` | 26 | Token budget levers, maxTokens and quota, structured-output schema lint, CountTokens factors, budget-compliance SQL (Lab 26.1). |
| `ch27-prompt-caching/` | 27 | Per-tenant cache TTL planner, tenant-safe prompt builder, cache probe, cache-by-tenant SQL (Lab 27.1). |
| `ch28-batch-inference/` | 28 | Batch with on-demand fallback, job sizing from Service Quotas, cache-versus-batch crossover, batch-discount SQL (Lab 28.1). |
| `ch29-cross-region/` | 29 | Geographic versus global per tenant with cache risk, profile audit, deny-global IAM and SCP, residency and price-mapping SQL (Lab 29.1). |
| `ch30-guardrails/` | 30 | Guardrail cost per placement and break-even incident rate, free-text prompt-attack check, assistant guardrail stack, guardrail spend SQL (Lab 30.1). |
| `ch31-sagemaker-inference/` | 31 | Real-time, async, serverless and batch transform priced per traffic shape, serverless deployment, hosting spend by option SQL (Lab 31.1). |
| `ch32-inference-components/` | 32 | 415 per-tenant models: dedicated, inference components, MME with LRU cold-load replay; IC and MME attribution (Formulas 32.1, 32.2), MME deployment and cache metrics (Labs 32.1, 32.2). |
| `ch33-gpu-utilization/` | 33 | GPU busy vs SM activity vs tensor activity, SLO capacity used and cost per 1,000 units, Container Insights GPU pull, GPU cost per unit SQL (Lab 33.1). |
| `ch34-right-sizing/` | 34 | Layouts tested on accelerator, host vCPU and memory, accelerator support and availability; instance-shape check; accelerated instance-hours SQL (Lab 34.1). |
| `ch35-autoscaling/` | 35 | Erlang C queueing floor, availability floor, scale-to-zero economics (Formula 35.2), inference component scale to zero, KEDA schedule, hour-of-day SQL (Lab 35.1). |
| `ch36-commitments/` | 36 | Commitment level (Formula 36.1), lock-in (36.2), Compute vs EC2 Instance vs SageMaker AI Savings Plans, Cost Explorer recommendation, utilization and coverage SQL (Lab 36.1). |
| `ch37-self-host-breakeven/` | 37 | Bedrock versus self-hosted gpt-oss-20b break-even (Formula 37.1), Bedrock request-profile probe, volume-versus-break-even SQL (Lab 37.1). |
| `ch38-rag-anatomy/` | 38 | RAG cost by stage (Formula 38.1), volume sweep, traced RAG request (Retrieve with rerank, Converse, ApplyGuardrail), cost-by-stage SQL (Lab 38.1), `batch6` snapshot builder. |
| `ch39-vector-stores/` | 39 | OpenSearch Serverless vs S3 Vectors vs Aurora pgvector vs managed knowledge base, corpus/query sweep, rerank break-even (Formula 39.2), S3 Vectors lab, cost-per-query SQL (Lab 39.1). |
| `ch40-retrieval-tuning/` | 40 | Chunk size, top-k and reranking grid against the answer-quality SLO (Formula 40.1), retrieval hit-rate evaluation, canary SQL (Lab 40.1). |
| `ch41-agent-anatomy/` | 41 | Agent task cost by component (Formula 41.1), agent vs workflow vs workflow-then-agent per category (41.2), session cost from AgentCore usage logs, component SQL (Lab 41.1). |
| `ch42-agent-controls/` | 42 | Turn caps, loop detection, history pruning (Formula 42.1), maximum spend per task (42.2), budget guard in the Converse loop, Gateway rate limit, runaway-task SQL (Lab 42.1). |
| `ch43-evaluation/` | 43 | Sample sizes (Formulas 43.1, 43.3), judge correction (43.2), assistant and agent evaluation plans, judge and online evaluation lab, evaluation-spend SQL (Lab 43.1). |
| `ch44-shared-allocation/` | 44 | Shared platform pool, four allocation methods compared with activity truth (Formula 44.1), NAT vs VPC endpoint (44.2), gateway driver export, activity allocation SQL (Lab 44.1). |
| `ch45-tenant-attribution/` | 45 | Tenant attribution at four evidence levels, tenant cost statement reconciled to CUR (Query 45.1), statement publisher (Lab 45.1). |
| `ch46-forecasting/` | 46 | Driver forecast with decision log and pipeline (Formula 46.1), rolling-origin backtest, Cost Explorer forecast recorder, forecast-error SQL (Lab 46.1). |
| `ch47-anomaly-detection/` | 47 | Loss by detection latency (Formulas 47.1, 47.2), token anomaly alarms and Cost Anomaly Detection (Lab 47.1), per-tenant daily anomaly SQL. |
| `ch48-budgets/` | 48 | Value of automatic stops by scope (Formula 48.1), AI cost budgets with Bedrock blocking and per-principal budgets (Lab 48.1), tenant quota, commitment SCP, budget-fit SQL. |
| `ch49-showback/` | 49 | Report cadence (Formula 49.1), masking example, Quick Suite cost, weekly exception digest and monthly dataset (Lab 49.1), weekly CPSO SQL. |
| `ch50-chargeback/` | 50 | COGS per tenant, per seat vs per outcome vs per token, price floors (Formulas 50.1, 50.2), Marketplace metering (Lab 50.1), tenant margin SQL. |
| `ch51-governance/` | 51 | Approver tiers (Formula 51.1), model approval checklist, approved-models SCP (Lab 51.1), decision-log accuracy SQL. |
| `ch52-security-cost/` | 52 | Control classification and cost (Formula 52.1), metadata guard, Bucket Keys and scoped data events (Lab 52.1), metadata hygiene SQL. |
| `ch53-playbook/` | 53 | 30/60/90-day plan from a dependency-aware savings density (Formula 53.1), with the chargeback lane; readiness checks for days 30, 60 and 90 from AWS signals. |
| `ch54-worksheet/` | 54 | Unit-economics worksheet in Python and `companyasaasprod-worksheet.xlsx` (live formulas), inputs from Athena (Query 54.1), and `formulas.csv`, the index of every numbered formula. |
| `ch55-anomaly-runbook/` | 55 | Severity (Formula 55.1), eight anomaly playbooks, dry-run containment actions (Lab 55.1), Logs Insights top principals, and the what-changed SQL (Query 55.1). |
| `appendices/` | A to C | Builds the three appendices: IAM policy reference checked against a Service Authorization Reference snapshot, CUR 2.0 column reference, and glossary. |
| `back-matter/` | Back matter | Builds the acronym list and the section-level index from the manuscript (`build_back_matter.py`, `acronyms.yaml`, `index_terms.yaml`). |

## Disclaimer

All materials in this repository, including code snippets, scripts, infrastructure templates, IAM policies, SQL queries, pricing datasets, cost calculators, financial models, diagrams, labs, and implementation examples, are provided “as is,” without warranty of any kind, express or implied, for educational and informational purposes only.

This book has been developed using generative AI under human direction. The materials may contain inaccuracies, omissions, outdated information, or AI-generated errors. No guarantee is made regarding their accuracy, completeness, reliability, suitability, or fitness for any particular purpose.

AWS pricing, service capabilities, quotas, billing models, discount structures, and regional availability are subject to change. Pricing snapshots and measured values reflect their respective sources, dates, and assumptions. Cost estimates, forecasts, calculations, and projected savings are context-dependent and should not be interpreted as guaranteed financial outcomes.

Actual costs and savings may vary significantly depending on workload characteristics, usage patterns, deployment configurations, geographic regions, contractual arrangements, pricing commitments, and operational practices. Readers are responsible for independently verifying current pricing and service capabilities using official AWS documentation and pricing resources.

Running the examples, scripts, queries, infrastructure templates, and labs provided in this repository may incur AWS and third-party service charges. Budget alerts, monitoring mechanisms, and cost controls do not guarantee that spending will remain within predefined limits.

You are responsible for using only AWS accounts and environments you own or are authorized to use, independently reviewing and securing all implementations, protecting credentials and sensitive information, configuring appropriate access permissions and spending controls, monitoring resource consumption, and removing resources that are no longer required.

All cost optimization recommendations require independent assessment, validation, and testing before production deployment. Readers should evaluate their potential impact on model quality, accuracy, performance, reliability, availability, security, compliance, and business outcomes.

To the maximum extent permitted by applicable law, the curator, maintainer, and contributors accept no liability for any damages, unexpected AWS or third-party charges, financial losses, inaccurate forecasts, unrealized savings, data loss, security incidents, service disruptions, performance degradation, or other consequences arising from the use of or reliance on these materials.

This book is an independent educational publication and is not affiliated with, endorsed by, or sponsored by Amazon Web Services (AWS). All trademarks, service names, and product names belong to their respective owners.

The materials do not constitute financial, investment, accounting, tax, legal, regulatory, or compliance advice. Consult qualified professionals and responsible organizational stakeholders wherever appropriate.

Use these materials at your own risk and exercise independent professional judgment.

## Open Knowledge Initiative

*AI FinOps on AWS* is an open knowledge initiative designed to help engineers, architects, and technology leaders understand, measure, forecast, and optimize the cost of running AI workloads on AWS.

Its goal is to equip practitioners with practical frameworks, architectural patterns, and cost optimization strategies to balance financial efficiency, model quality, performance, reliability, and business value throughout the AI lifecycle.

This book is freely accessible to the global technology community. Readers are encouraged to explore the material, apply the concepts, share the repository, and contribute to its continuous improvement. Attribution to the original repository is appreciated.

### Open Access

This book is free for everyone.

- No registration, subscription, or membership is required.
- There is no paywall of any kind.
- It is open to technology professionals anywhere in the world.
- Readers are encouraged to share what they learn and engage with the community.

### Content Development Philosophy

The book follows a human-led, AI-generated approach to knowledge development. It draws on enterprise architecture principles, technology leadership experience, structured research, and scenario-based learning grounded in real practice.

Generative AI speeds up the work of synthesizing knowledge, exploring concepts, drafting content, and refining the writing. Human judgment stays in charge of the substance: the curriculum design, the learning objectives, the critical evaluation of ideas, and whether they hold up in an enterprise setting.

The initiative is curated and maintained by **Sanjoy Kumar Malik**.

### Continuous Improvement

This book is a living knowledge repository. It is kept current with a commitment to technical accuracy, enterprise relevance, and practical value. AWS services, pricing models, and AI workload economics change often, so the guidance here is revisited as they evolve.

The material is meant for professional development and education. Readers should evaluate the concepts, frameworks, and recommendations critically, apply their own professional judgment, and adapt them to their own organizational and business contexts. Pricing and service details should always be confirmed against current AWS documentation before they inform financial decisions.

Feedback makes the book better. Suggestions, constructive criticism, and alternative perspectives are all welcome, and they help improve its quality, depth, and practical relevance.

## Safety

- Labs that create AWS resources list their **cost exposure** and **cleanup** in the book. Run cleanup.
- IAM policies are least-privilege for the lab; replace `ACCOUNT_ID` and other placeholders.
- Never put customer data in sample files or in Bedrock request metadata.
- Lab 4.1 changes the account-level Bedrock invocation logging setting for the Region. Check the existing configuration first.
