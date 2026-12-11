# Chapter 14. The Cost of Document Ingestion and Processing

> **Field decision.** Which pages need OCR, which can skip it, and which tool should turn a page into something a model can use?

## 14.1 The placeholder, replaced

[Chapter 3](03-ai-unit-economics.md) charged every CompanyASaaSProd invoice USD 0.010 for "document processing," a placeholder marked for this chapter. Here is the measured number. CompanyASaaSProd receives 1.2 million invoices a month with a weighted average of 2.275 pages (CompanyB 2.1, CompanyC 3.4, CompanyD 1.6, long tail 1.8): 2.73 million pages. Every page goes through Amazon Textract asynchronous text detection, priced per page in monthly tiers (Price List AmazonTextract offer 20261118001926, us-east-1):

| Usage type | First 1M pages/month | Above 1M |
|---|---|---|
| `USE1-AsyncTextPagesProcessed` (DetectDocumentText, async) | USD 0.0015 | USD 0.0006 |
| `USE1-AsyncLayoutPagesProcessed` (Layout) | USD 0.004 | USD 0.003 |
| `USE1-AsyncTablesPagesProcessed` (AnalyzeDocument Tables) | USD 0.015 | USD 0.010 |
| `USE1-AsyncFormsPagesProcessed` (AnalyzeDocument Forms) | USD 0.050 | USD 0.040 |
| `USE1-SyncExpensePagesProcessed` (AnalyzeExpense) | USD 0.010 | USD 0.008 |

```
(14.1) OCR cost/month = Σ_tiers pages_in_tier × rate_tier
       = 1,000,000 × 0.0015 + 1,730,000 × 0.0006 = USD 2,538
(14.2) per invoice    = 2,538 / 1,200,000 = USD 0.002115
```

The placeholder overstated document processing by a factor of 4.7. With the measured figure, CompanyASaaSProd's Claude Haiku 4.5 CPSO falls from USD 0.1816 to USD 0.1737 [ILLUSTRATIVE quality, MEASURED prices]. [Chapter 3](03-ai-unit-economics.md)'s worked example keeps the placeholder so that it stays reproducible. From this chapter on, calculators read `verified_from_later_chapters.document_processing` in [`common/companyasaasprod_assumptions.yaml`](../common/companyasaasprod_assumptions.yaml). The simulated bill used in Chapters 9 to 13 also still carries the placeholder.

Two observations shape the rest of the chapter. First, the tiers make the marginal page cost USD 0.0006, so the per-page saving from skipping OCR is small; what matters is the *number* of pages you skip. Second, at USD 0.0021 per invoice, OCR is 1.2 percent of CPSO. Cutting it in half is worth doing, and worth exactly one engineer-week, not a quarter. The bigger lever is the choice of tool, because a wrong choice multiplies cost by 40.

## 14.2 Five ways to turn a page into text

| Option | What happens | Billing unit |
|---|---|---|
| **A. OCR everything** | Textract text detection on every page; OCR text goes to the extraction model | Textract pages |
| **B. Route by text layer** | Born-digital PDF pages (with an embedded text layer) are read directly on AWS Lambda; only image-only pages go to Textract | Textract pages for scanned pages only; Lambda GB-seconds |
| **C. Route and cache** | B, plus a content-hash cache that skips re-submitted identical documents entirely, including the model call | As B, minus duplicates |
| **D. Bedrock Data Automation, custom output** | A blueprint returns the invoice fields; replaces both OCR and the LLM extraction | USD 0.040 per page (`USE1-DataAutomation-Custom-PagesProcessed`), plus USD 0.0005 per field above 30 |
| **E. PDF straight to the model** | No OCR. The PDF goes to Claude Haiku 4.5 as a Converse document block | Model input tokens |

Option E needs a detail that is easy to miss. Claude's PDF support converts each page to text *and* an image. Each page's image uses at most 1,568 visual tokens, on top of the page's text tokens, which typically run 1,500 to 3,000 per page (Anthropic, "PDF support," retrieved 2026-12-10). On Amazon Bedrock's Converse API, Claude gets the visual representation only when citations are enabled for the document. Without citations, Converse falls back to text extraction (AWS Builder Center, "Claude PDF support on Amazon Bedrock"; Bedrock Converse `DocumentBlock.citations`). Measure your own pages with the Bedrock `CountTokens` API before you budget. Option E's cost is dominated by the image tokens you add, not by the OCR you remove.

## 14.3 Worked example: CompanyASaaSProd's options compared

[`ch14-ingestion/ingestion_cost.py`](../ch14-ingestion/ingestion_cost.py) prices each option for one month and feeds the result into [Chapter 3](03-ai-unit-economics.md)'s CPSO calculator (Formulas 3.1 to 3.4). The assumptions, all [ILLUSTRATIVE] until you measure them with Lab 14.1:

- 45 percent of pages are born digital.
- 2.5 percent of submissions are byte-identical re-sends.
- Text-layer extraction takes 0.3 seconds per page on a 1 GB Arm Lambda function.
- Option E adds 1,568 image tokens per page and the same text tokens as OCR.
- Option D has the same quality as Claude Haiku 4.5.

```
option            doc USD/month  doc USD/inv  model USD/inv     CPSO      vs A
A ocr_all                 2,538      0.00212        0.01151   0.1737   +0.0000
B route                   1,806      0.00151        0.01151   0.1731   -0.0006
C route_cache             1,788      0.00149        0.01123   0.1728   -0.0009
D bda_custom            109,200      0.09100        0.00000   0.2514   +0.0777
E claude_pdf                  0      0.00000        0.01562   0.1757   +0.0020
```

Three findings:

1. **Routing pays, modestly.** Option B saves USD 732 a month, a 29 percent cut in document cost. Most of the saving is in the cheap upper tier, so it is smaller than the 45 percent page reduction suggests. The Lambda cost is about USD 5.
2. **Caching duplicates pays more than its OCR saving.** Option C's extra USD 18 of OCR saving is noise. The real saving is the skipped model call: 2.5 percent of USD 0.0115. A content hash is the cheapest cost control in the pipeline.
3. **The "simpler" tools cost more per outcome.** Option E removes a service and adds USD 0.0041 of model tokens per invoice, which is twice what the OCR cost. Option D removes two services and costs 43 times more per invoice than OCR. For D to break even, it would have to cut the human-review rate by 2.58 percentage points. Haiku's whole human-review rate is 2.25 percent, so D cannot pay for itself on review savings alone.

That does not make D or E wrong for every workload. They are the right answer when your pages are hard. Examples are handwriting, stamps, rotated scans, and multi-column tables where OCR text loses structure, or a low volume where engineering time is the scarce resource. They are the wrong answer when, as at CompanyASaaSProd, OCR text plus a small model already validates 97.75 percent of invoices. **Choose the tool per page class, not per pipeline.** CompanyASaaSProd routes the 3 percent of pages that its validator flags as "table structure lost" ([Chapter 17](17-data-quality-as-a-cost-lever.md)) to Textract Layout, at USD 0.003 a page above the first million, instead of sending everything to a more expensive tool.

## 14.4 Which pages need OCR

A page needs OCR when it has no usable text layer. It does not need OCR because it is a PDF, because it came from a scanner's email address, or because a producer field says so. Many scanners write PDFs with an OCR text layer of their own, and many accounting systems write image-only PDFs. Decide per page, from the content:

- **Text layer present and long enough** (CompanyASaaSProd: at least 200 characters): read it. pypdf on Lambda, no OCR.
- **Text layer absent or too short:** OCR this page only. Textract bills per page processed, so [`page_router.py`](../ch14-ingestion/page_router.py) copies just those pages into a smaller PDF before calling `StartDocumentTextDetection`.
- **Text layer present but garbage** (wrong encoding, a scanner's bad OCR): the extraction validator catches it on the first attempt. Route that sender's documents to OCR by rule after two failures. [Chapter 17](17-data-quality-as-a-cost-lever.md) measures the cost of this "bad data."

**Cache intermediate results by content hash.** Hash the submitted bytes with SHA-256 before anything else. Store OCR output and the validated extraction under that hash. A re-sent invoice, a supplier who emails the same PDF to two inboxes, a retry after a downstream timeout: all become cache hits. Keep the cache for 30 days ([Chapter 15](15-storage-tiers-and-lifecycle.md)); re-sends after that are rare.

## 14.5 Lab 14.1: Route pages and measure your born-digital share

**Status:** [`page_router.py`](../ch14-ingestion/page_router.py), [`measure_corpus.py`](../ch14-ingestion/measure_corpus.py), [`make_sample_invoice.py`](../ch14-ingestion/make_sample_invoice.py), [`ingestion_cost.py`](../ch14-ingestion/ingestion_cost.py) [TESTED-OFFLINE] (5 tests, botocore Stubber for S3 and Textract). Live Textract call [UNTESTED].

### Prerequisites

- Python packages `pypdf` and `reportlab` (in [`requirements.txt`](../requirements.txt)).
- For the live step: an S3 staging bucket and a cache bucket in the AI account, us-east-1, with Textract access.
- A sample of at least 500 of your own documents, for the measurement. Use documents you are permitted to process; never put customer documents in the repository.

### Least-privilege permissions

[`ch14-ingestion/iam-policy-lab-14-1.json`](../ch14-ingestion/iam-policy-lab-14-1.json): `textract:StartDocumentTextDetection` and `GetDocumentTextDetection` (Textract does not support resource-level permissions for these actions), `s3:PutObject` and `GetObject` on the `ocr-staging/` and `ocr-cache/` prefixes only, and `s3:ListBucket` on the cache prefix so that a cache miss returns 404 rather than 403.

### Execution

```bash
cd ch14-ingestion
python3 -m pytest -q
python3 make_sample_invoice.py /tmp/sample-invoice.pdf
python3 page_router.py /tmp/sample-invoice.pdf                         # plan only, no AWS calls
python3 ingestion_cost.py                                              # the Section 14.3 table
python3 measure_corpus.py samples/                                     # your born-digital and duplicate shares
# live: OCR only the scanned pages
python3 page_router.py /tmp/sample-invoice.pdf --staging-bucket <staging> --cache-bucket <cache>
```

### Expected output

For the generated sample [TESTED-OFFLINE output]:

```json
{"hash": "<64 hex>", "cache_hit": false, "ocr_pages": [3], "text_pages": [1, 2]}
```

With `--staging-bucket`, a Textract `JobId` [SIMULATED OUTPUT]. Read the result with `aws textract get-document-text-detection --job-id <id>`; it reports `DocumentMetadata.Pages: 1`, the page you paid for.

### Cost exposure

One page of async text detection: USD 0.0015. Lambda and S3: under USD 0.01. Measuring 500 local documents: no AWS cost.

### Cleanup

```bash
aws s3 rm s3://<staging>/ocr-staging/ --recursive
aws s3 rm s3://<cache>/ocr-cache/ --recursive
```

Then set the born-digital share and duplicate share you measured in `ASSUMPTIONS` in [`ingestion_cost.py`](../ch14-ingestion/ingestion_cost.py) and rerun it.

## 14.6 Verification checklist

- [ ] Document-processing cost per invoice comes from the bill (Textract and Bedrock Data Automation usage types divided by submissions), not from a placeholder.
- [ ] Every page is routed by its own text layer, not by file type or sender.
- [ ] Only pages that need OCR are sent to OCR.
- [ ] A content-hash cache sits in front of OCR *and* the model call, and its hit rate is a metric.
- [ ] Each document tool (Layout, Tables, Forms, AnalyzeExpense, Data Automation, PDF-to-model) is used only for the page classes where it raised CPSO-relevant quality in a test.
- [ ] Image-token cost was measured with `CountTokens` on your own pages before adopting PDF-to-model.
- [ ] Textract jobs and staging objects carry `feature` and `cost-pool` tags or run in an account whose tag says so ([Chapter 9](09-tagging-strategy.md)).
