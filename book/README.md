<p align="center"><img src="images/cover.jpg" width="320" alt="AI FinOps on AWS by Sanjoy Kumar Malik"></p>

# AI FinOps on AWS

**A Practical Guide to Measuring, Forecasting, and Optimizing AI Costs**

**Sanjoy Kumar Malik**

The full text of the book in Markdown. The code, queries, templates and data the chapters use are in the [companion repository](../README.md) around this folder. Read the [Copyright and Notices](00a-title-and-copyright.md#copyright-and-notices) page, including the limitation of liability, before you run any lab.

## Front matter

- [Title, Copyright and Notices](00a-title-and-copyright.md)
- [Preface](00b-preface.md)
- [Annotated Table of Contents](00c-annotated-table-of-contents.md)

## Part I: The Decision and Its Economics

- [Chapter 1. The One Decision: Cost per Successful Outcome](01-the-one-decision.md)
- [Chapter 2. Defining a Successful Business Outcome](02-defining-successful-outcomes.md)
- [Chapter 3. AI Unit Economics: Formulas, Units, and the Cheaper-Model Trap](03-ai-unit-economics.md)
- [Chapter 4. The Running Workload: CompanyASaaSProd](04-the-running-workload-companyasaasprod.md)
- [Chapter 5. How AWS Bills AI Workloads](05-how-aws-bills-ai.md)
- [Chapter 6. Pricing Data You Can Reproduce](06-pricing-data-you-can-reproduce.md)

## Part II: Cost Data Foundations

- [Chapter 7. CUR 2.0 with AWS Data Exports and Amazon Athena](07-cur2-data-exports-athena.md)
- [Chapter 8. Account Structure for AI Workloads](08-account-structure.md)
- [Chapter 9. Tagging Strategy and Cost Allocation Tags for AI](09-tagging-strategy.md)
- [Chapter 10. Attributing Amazon Bedrock Usage](10-attributing-bedrock-usage.md)
- [Chapter 11. Application Telemetry with Tenant Context](11-application-telemetry.md)
- [Chapter 12. Joining Telemetry to the Bill: The Transaction Cost Ledger](12-joining-telemetry-to-the-bill.md)
- [Chapter 13. Cost Categories and Split Cost Allocation Data](13-cost-categories-and-split-cost-allocation.md)

## Part III: Data Preparation

- [Chapter 14. The Cost of Document Ingestion and Processing](14-document-ingestion-and-processing.md)
- [Chapter 15. Storage Tiers and Lifecycle for AI Data](15-storage-tiers-and-lifecycle.md)
- [Chapter 16. Embedding Pipeline Economics](16-embedding-pipeline-economics.md)
- [Chapter 17. Data Quality as a Cost Lever](17-data-quality-as-a-cost-lever.md)

## Part IV: Model Training and Fine-Tuning

- [Chapter 18. Prompt, Retrieve, Fine-Tune, or Train](18-prompt-retrieve-fine-tune-or-train.md)
- [Chapter 19. Amazon Bedrock Model Customization Costs](19-bedrock-model-customization-costs.md)
- [Chapter 20. SageMaker AI Training Jobs](20-sagemaker-ai-training-jobs.md)
- [Chapter 21. Large-Scale Training Capacity](21-large-scale-training-capacity.md)
- [Chapter 22. The Cost of Experimentation and Evaluation](22-cost-of-experimentation-and-evaluation.md)
- [Chapter 23. Measuring Training Return on Investment](23-measuring-training-roi.md)

## Part V: Amazon Bedrock Inference

- [Chapter 24. Bedrock Pricing Modes and Service Tiers](24-bedrock-pricing-modes-and-service-tiers.md)
- [Chapter 25. Model Selection and Routing](25-model-selection-and-routing.md)
- [Chapter 26. Prompt and Output Token Budgets](26-prompt-and-output-token-budgets.md)
- [Chapter 27. Prompt Caching](27-prompt-caching.md)
- [Chapter 28. Batch Inference](28-batch-inference.md)
- [Chapter 29. Cross-Region Inference and Region Economics](29-cross-region-inference-and-region-economics.md)
- [Chapter 30. Guardrails, Security Controls, and Their Cost](30-guardrails-security-controls-and-their-cost.md)

## Part VI: Amazon SageMaker AI and GPU Utilization

- [Chapter 31. SageMaker AI Inference Options](31-sagemaker-ai-inference-options.md)
- [Chapter 32. Multi-Tenant Hosting with Inference Components](32-multi-tenant-hosting-with-inference-components.md)
- [Chapter 33. Measuring GPU Utilization](33-measuring-gpu-utilization.md)
- [Chapter 34. Right-Sizing Accelerated Instances](34-right-sizing-accelerated-instances.md)
- [Chapter 35. Autoscaling and Scale to Zero](35-autoscaling-and-scale-to-zero.md)
- [Chapter 36. Commitments for AI Compute](36-commitments-for-ai-compute.md)
- [Chapter 37. Self-Hosting versus Bedrock: The Break-Even](37-self-hosting-versus-bedrock-the-break-even.md)

## Part VII: RAG and Agentic Workflows

- [Chapter 38. The Cost Anatomy of RAG](38-the-cost-anatomy-of-rag.md)
- [Chapter 39. Vector Store Economics](39-vector-store-economics.md)
- [Chapter 40. Retrieval Quality versus Cost](40-retrieval-quality-versus-cost.md)
- [Chapter 41. The Cost Anatomy of Agents](41-the-cost-anatomy-of-agents.md)
- [Chapter 42. Controlling Agent Loops](42-controlling-agent-loops.md)
- [Chapter 43. Evaluation Economics](43-evaluation-economics.md)

## Part VIII: Multi-Tenant Attribution and Financial Operations

- [Chapter 44. Allocating Shared Platform Costs](44-allocating-shared-platform-costs.md)
- [Chapter 45. Tenant-Level Attribution and the Tenant Cost Statement](45-tenant-level-attribution-and-the-tenant-cost-statement.md)
- [Chapter 46. Forecasting AI Spend](46-forecasting-ai-spend.md)
- [Chapter 47. Anomaly Detection](47-anomaly-detection.md)
- [Chapter 48. Budgets and Guardrails on Spend](48-budgets-and-guardrails-on-spend.md)
- [Chapter 49. Showback](49-showback.md)
- [Chapter 50. Chargeback and Pricing AI Features](50-chargeback-and-pricing-ai-features.md)
- [Chapter 51. FinOps Governance for AI](51-finops-governance-for-ai.md)
- [Chapter 52. Security and Compliance Costs](52-security-and-compliance-costs.md)

## Part IX: Operating Model

- [Chapter 53. The 30/60/90-Day Adoption Playbook](53-the-30-60-90-day-adoption-playbook.md)
- [Chapter 54. The Unit-Economics Worksheet](54-the-unit-economics-worksheet.md)
- [Chapter 55. The Cost Anomaly Runbook](55-the-cost-anomaly-runbook.md)

## Appendices and back matter

- [Appendix A. IAM Policy Reference for All Labs](56-appendix-a-iam-policy-reference.md)
- [Appendix B. CUR 2.0 Column Reference for AI Workloads](57-appendix-b-cur2-column-reference.md)
- [Appendix C. Glossary](58-appendix-c-glossary.md)
- [Acronyms and Abbreviations](59-acronyms-and-abbreviations.md)
- [Index](60-index.md)
- [About the Author](61-about-the-author.md)
