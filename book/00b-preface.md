# Preface

Every AI cost conversation I have joined eventually arrives at the same question, usually an hour later than it should have: *What does it cost us to get one thing done correctly?* Not one token. Not one GPU hour. One invoice posted, one claim adjudicated, one support case resolved, one contract clause flagged. Token prices are falling, GPU instances are getting better, and yet many AI programs are getting more expensive per unit of business value, because the bill they watch is not the bill they pay. The bill they pay includes retries, human review, rework, idle capacity, logging, retrieval, and the shared platform that nobody wants to own.

This book is organized around one decision that recurs in every chapter:

> **How do we reduce the cost per successful business outcome while meeting quality, latency, reliability, and security requirements?**

Each chapter applies that decision to one lever: a billing mechanism, a data source, a model choice, an infrastructure option, or a governance control. Each chapter gives you a field decision you can take to a design review, a worked example with reproducible numbers, a verification checklist, and, where implementation is relevant, a lab you can run in your own AWS account.

## Who this book is for

- **Cloud architects** who must design AI platforms that are attributable from the first request.
- **AI engineering leaders** who must defend model and infrastructure choices in terms the CFO accepts.
- **FinOps practitioners** who know the Cost and Usage Report well but are new to tokens, GPUs, and evaluation.
- **Platform teams** who run shared AI services for many internal or external tenants and must allocate their cost fairly.

You should be comfortable with the AWS CLI, Python 3.11 or later, SQL, and basic IAM. You do not need to be a machine learning researcher.

## How the book is organized

Fifty-five short chapters in nine parts. Parts I and II build the measurement system: unit economics, AWS billing data, and the join from application telemetry to the bill. Parts III through VII apply it to the AI lifecycle: data preparation, training and fine-tuning, Amazon Bedrock inference, Amazon SageMaker AI and GPUs, retrieval-augmented generation (RAG), and agents. Part VIII covers multi-tenant attribution and the financial operations that sit on top: forecasting, anomaly detection, budgets, showback, chargeback, and governance. Part IX closes with a 30/60/90-day adoption playbook, a unit-economics worksheet, and a cost anomaly runbook.

## The running workload

One fictional multi-tenant SaaS product, **CompanyASaaSProd**, runs through every chapter. CompanyASaaSProd extracts, validates, and posts supplier invoices into customers' ERP systems, answers accounts-payable policy questions with RAG, and resolves invoice exceptions with an agent. [Chapter 4](04-the-running-workload-companyasaasprod.md) defines it completely. By [Chapter 12](12-joining-telemetry-to-the-bill.md) you will be able to trace one invoice from its application trace to its share of the AWS bill. By [Chapter 45](45-tenant-level-attribution-and-the-tenant-cost-statement.md) you will produce a tenant cost statement for each of CompanyASaaSProd's customers.

## Conventions

**Region and pricing date.** Unless a section says otherwise, every price is for `us-east-1`, on-demand, in USD, as published in the AWS Price List Bulk API index dated `2026-12-10T02:11:06Z`. The companion repository contains the exact snapshot ([`common/pricing/prices-us-east-1-2026-12-10.json`](../common/pricing/prices-us-east-1-2026-12-10.json)) and the script that produced it ([`ch06-pricing-data/snapshot_prices.py`](../ch06-pricing-data/snapshot_prices.py)). When prices change, rerun the script and every calculator in the repository recomputes. Never trust a price in a book, including this one, without checking the date.

**Evidence labels.** Every number and every block of code or output carries one of these labels:

| Label | Meaning |
|---|---|
| **[MEASURED]** | Observed by the author from a real system or a real public API on the stated date. |
| **[ILLUSTRATIVE]** | An assumption chosen to teach a mechanism. Plausible, not measured. Replace it with your own data. |
| **[SIMULATED OUTPUT]** | Output written to show the expected shape of a result. Your values will differ. |
| **[TESTED-OFFLINE]** | Code executed by the author without an AWS account (pure Python, public pricing API, local SQL engine, template linting). |
| **[UNTESTED]** | Code checked against official API references and SDK models but not executed against a live AWS account for this edition. Read it before you run it. |

**Formulas** are numbered by chapter (Formula 3.1 is the first formula in [Chapter 3](03-ai-unit-economics.md)) and collected in the unit-economics worksheet in Chapter 54.

**Lab format.** Every lab has the same six parts: *Prerequisites, Least-privilege permissions, Execution, Expected output, Cost exposure, Cleanup*, with a *Setup* step where installation is needed. Cost exposure states the worst case if you forget the cleanup step. You run every lab at your own risk and pay for what it creates; read the limitation of liability on the copyright page before you start.

**Companion repository.** The code, queries, templates and data are at <https://github.com/sanjoykumarmalik/ai-finops-on-aws>. Paths in the text are relative to the repository root, for example [`ch03-unit-economics/cpso_calculator.py`](../ch03-unit-economics/cpso_calculator.py). Directories are named `chNN-slug` and never renumbered. Shared code lives in [`common/`](../common/).

**Citations.** Service behavior, API parameters, and prices are based on official AWS sources: AWS documentation, the AWS Price List API, AWS pricing pages, AWS What's New posts, and AWS blogs, as they stood on the book's pricing date, 2026-12-10. AWS documentation changes without version numbers, so check the current page before you rely on a detail.
