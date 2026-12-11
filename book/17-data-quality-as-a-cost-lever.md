# Chapter 17. Data Quality as a Cost Lever

> **Field decision.** Which data-cleaning steps have a positive return on token spend?

## 17.1 Bad data is paid for three times

A bad document costs you more than the tokens it uses. CompanyASaaSProd pays for it three times. First, it pays for the tokens the model reads. Second, it pays for the retry when the output fails validation. Third, it pays for the reviewer who handles the document when the retry fails too. [Chapter 3](03-ai-unit-economics.md) priced the third payment at USD 3.00 per invoice: 4 minutes of a USD 45-per-hour AP specialist. One Claude Haiku 4.5 attempt costs USD 0.011 (6,000 input tokens at USD 1.10 per million plus 800 output tokens at USD 5.50 per million [MEASURED, Price List 2026-12-10]). A document that fails both attempts and reaches the review queue therefore costs USD 3.02. About 99.6 percent of that is the reviewer.

That ratio sets the priorities for this chapter. A cleaning step that removes tokens saves fractions of a cent per invoice. A step that keeps a document out of the review queue saves dollars per document. CompanyASaaSProd's 1.2 million monthly submissions produce about 27,000 reviews: 4.5 percent fail the first pass, and half of those fail the retry. The useful question for each step is how many of those reviews it removes and how many new failures it creates.

Every step in this chapter is scored with the same formulas:

- **Formula 17.1:** net saving = avoided downstream cost − cost of the step − quality cost
- **Formula 17.2:** ROI = net saving ÷ cost of the step
- **Formula 17.3:** CPSO after = (monthly cost − Σ net savings of adopted steps) ÷ successful outcomes

The quality cost is the money a step loses when it removes something the model needed, or rejects something that was a real invoice. ROI is reported, but it is not used to rank the steps. When a step costs USD 0.32 a month in Lambda time, any saving looks like a 1,000x return. Rank steps by net saving and by the size of their quality risk.

## 17.2 CompanyASaaSProd's six candidate steps

All steps run in the extraction-preparation Lambda function from [Chapter 14](14-document-ingestion-and-processing.md) (Arm, 1 GB), after OCR and before the model call. [`ch17-data-quality/dq_steps.py`](../ch17-data-quality/dq_steps.py) implements them in plain Python with no dependencies:

| Step | What it does | Where its saving comes from |
|---|---|---|
| S1 normalize | Collapses whitespace, dot leaders and rules | Input tokens |
| S2 strip boilerplate | Drops repeated page headers and footers. Replaces terms-and-conditions pages with only their payment-terms lines | Input tokens |
| S3 non-invoice filter | Keyword score first. Ambiguous documents go to Amazon Nova Micro; non-invoices are returned to the sender | Review queue |
| S4 broken text layer | Scores each born-digital page for garbage characters and sends failing pages to OCR | Review queue |
| S5 Layout for tables | Sends pages whose table structure was lost to Textract Layout | Retries and review queue |
| S6 near-duplicate hold | MinHash over the cleaned text, confirmed by invoice number | Extraction spend and duplicate payments |

Exact duplicates (byte-identical re-sends) are not on this list, because [Chapter 14](14-document-ingestion-and-processing.md)'s content-hash cache already removes them. [Chapter 14](14-document-ingestion-and-processing.md)'s option C is the baseline here: CPSO USD 0.1728 and USD 206,631 a month.

## 17.3 The failure budget

Before you credit a step with removing reviews, check that the causes you name fit inside the reviews you actually have. Otherwise the savings add up to more than the queue costs. `dq_roi.failure_budget()` performs this check [ILLUSTRATIVE shares]:

| Cause | Share | Reviews per month |
|---|---|---|
| Non-invoices (statements, remittance advices, quotes) | 0.8% of submissions | 9,600 |
| Broken text layer in born-digital PDFs | 0.2% of submissions | 2,400 |
| Table structure lost (5% of invoices, first pass 0.80) | | 6,000 |
| **Named causes** | | **18,000 of 27,000** |

The other 9,000 reviews are hard cases that no cleaning step will fix. If your own named causes add up to more than your queue, one of the shares is wrong. Measure them before you fund anything. Query 17.1 ([Section 17.6](#176-lab-171-profile-a-corpus-score-the-steps-and-measure-token-waste)) shows where your tokens go. A manual sample of 200 reviewed documents tells you why they failed.

## 17.4 Worked example: scoring the steps

```bash
python3 ch17-data-quality/dq_roi.py
```

```
step                                        avoided $   step $  quality $   net $/mo      ROI
S1 normalize OCR text                             331     0.32          0        331    1034x
S2 strip boilerplate, keep terms lines          1,586     0.48          0      1,586    3304x
S2x strip whole T&C pages (naive)               1,931     0.32     10,882     -8,952  -27973x
S3 reject non-invoices before extraction       10,354     9.76      3,108      7,236     741x
S4 detect broken text layers, OCR instead       7,064     3.44          0      7,061    2053x
S5 Textract Layout for lost-table pages        11,772   327.60          0     11,444      35x
S6 MinHash near-duplicate hold                 16,541     8.08          0     16,533    2046x

Review queue: 27,000/month; named causes 18,000 non_invoice 9,600, bad_text_layer 2,400, layout_tables 6,000
  non_invoice: 9,024 caught, 208 invoices wrongly rejected, 180,480 classified by Nova Micro; break-even false-reject rate 0.058%
  near_dup: 4,800 re-scans, 4,320 held; plus $11,016/month ERP exception work outside CPSO
Baseline CPSO (ch14 option C): $0.1728; monthly $206,631
Adopted normalize, strip_safe, non_invoice, bad_text_layer, layout_tables, near_dup: net $44,191/month; CPSO after $0.1369
```

Prices are [MEASURED]. Shares, timings and quality effects are [ILLUSTRATIVE]. Five results drive the decision.

**Token trimming is real money, but small money.** S1 and S2 together remove 1,390 of 6,000 input tokens per attempt. That saves USD 1,917 a month, under 1 percent of the bill. They are still worth doing, because they cost almost nothing and they also shorten latency.

**The naive version of a good step loses money.** S2x deletes whole terms-and-conditions pages. That removes 250 more tokens per attempt, but it also removes the "Net 30" and early-payment-discount lines that the extraction schema needs for the due date. A 0.6-point fall in first-pass rate costs USD 10,882 a month, against a token saving of USD 1,931. The `KEEP_LINE` pattern in `strip_boilerplate` exists to prevent this. Any step that removes content needs a list of the fields it must not remove, and a regression test ([Chapter 22](22-cost-of-experimentation-and-evaluation.md)) that checks first-pass rate before and after.

**Filtering pays through the review queue, and its false-reject rate decides whether it pays at all.** A statement of account sent in as an invoice fails validation twice. A reviewer then spends 1.5 minutes rejecting it, for a total of USD 1.15. S3 catches 9,024 of these a month. It does so by sending 180,480 ambiguous documents (15 percent of invoices and 20 percent of non-invoices) to Nova Micro, at about 1,500 input tokens each. That costs USD 9.76 a month. The cost that matters is the 208 real invoices it rejects. At USD 15 each (supplier resubmission and late-payment risk [ILLUSTRATIVE]), they cost USD 3,108. The break-even false-reject rate is 0.058 percent of invoices. Above that rate, the filter loses money. For this reason the keyword stage rejects only on strong negative terms ([Section 17.5](#175-thresholds-that-protect-revenue)), and everything uncertain goes to the classifier.

**Fixing an input beats retrying an output.** S4 and S5 are both input fixes. S4 sends 2,400 invoices a month to OCR at Textract's marginal rate. CompanyASaaSProd is past the first million pages, so the rate is USD 0.0006 per page. That keeps them out of a review queue that costs USD 3.02 per document. S5 pays USD 0.004 per page for Textract Layout on 81,900 pages. It raises first pass on those invoices from 0.80 to 0.93 and cuts their expected cost from USD 0.313 to USD 0.117. S5 has the "worst" ROI in the table (35x) and the third-largest net saving. This is why ROI does not rank the steps.

**Some of a step's value falls outside CPSO.** S6 holds 4,320 rescanned invoices a month before extraction. The CPSO credit counts the extraction spend it avoids and the duplicate payments it prevents. Those duplicate payments are part of [Chapter 3](03-ai-unit-economics.md)'s 0.3 percent escape rate, at USD 30 of rework each. The step also removes USD 11,016 of ERP duplicate-exception work, which [Chapter 3](03-ai-unit-economics.md)'s CPSO never included. Report that saving separately. Do not add it to CPSO.

The adopted steps reduce CPSO from USD 0.1728 to USD 0.1369. Formula 17.3 also removes the rejected non-invoices from the denominator. In [Chapter 3](03-ai-unit-economics.md)'s model, a statement that a reviewer "resolved" counted as a successful outcome. It was not one, and counting it overstated the baseline's success rate.

## 17.5 Thresholds that protect revenue

Three thresholds in [`dq_steps.py`](../ch17-data-quality/dq_steps.py) matter more than their code size suggests. Tune each one on a labelled sample before you trust it.

**Near-duplicate similarity.** Invoices from the same supplier template are textually very similar. In the lab corpus, two *different* invoices from one template score 0.77 MinHash similarity. A rescan of the same invoice scores 1.0. A threshold of 0.90 separates them in this corpus. CompanyASaaSProd adds a second check anyway: a pair is held only when the invoice numbers also match. Pairs that are similar but have different numbers are labelled `template_match_keep` and are processed normally. If a near-duplicate check drops a real invoice, the supplier is not paid. That costs more than every token in this chapter.

**Non-invoice rejection.** `route_document` rejects a document only when its score is 0 or below. Each non-invoice term subtracts 3, so one "statement of account" outweighs three invoice terms. Documents scoring from 1 to 4 go to the classifier. The classifier's `maxTokens` is 5 and its input is capped at 6,000 characters, so its worst-case cost is fixed.

**Text-layer quality.** Pages that score under 0.85 go to OCR. Broken font encodings produce private-use code points and replacement characters. The lab's broken page scores 0.21, and clean pages score 0.99. Pages in other languages and scripts need their own character set. Extend the allowed characters for each tenant locale before you turn this on for a tenant outside the EU or US.

**MinHash or embeddings?** [Chapter 16](16-embedding-pipeline-economics.md) priced invoice embeddings at about 1.8 billion Titan V2 tokens a month: USD 36 on-demand, plus the vector store. MinHash runs inside the Lambda function you already pay for. It needs one S3 GET and one PUT of a per-vendor signature file per invoice, which costs USD 8 a month in all. It is also deterministic, so a hold can be explained to an auditor. Start with MinHash. Add embeddings only if your review sample shows duplicates that differ in wording, such as a re-issued invoice in a different template.

## 17.6 Lab 17.1: Profile a corpus, score the steps, and measure token waste

**Status:** [`dq_steps.py`](../ch17-data-quality/dq_steps.py), [`dq_roi.py`](../ch17-data-quality/dq_roi.py), [`profile_corpus.py`](../ch17-data-quality/profile_corpus.py), [`classify_ambiguous.py`](../ch17-data-quality/classify_ambiguous.py), and Query 17.1 are [TESTED-OFFLINE]. There are 5 tests, which use botocore Stubber for `Converse` and DuckDB for the SQL. The live classifier call and Athena run are [UNTESTED].

### Prerequisites

- Python 3.11 and `pip install -r requirements.txt`.
- For the classifier step: access to Amazon Nova Micro in us-east-1, through the `us.amazon.nova-micro-v1:0` inference profile.
- For Query 17.1: the [Chapter 12](12-joining-telemetry-to-the-bill.md) ledger database, which holds the `bedrock_invocations_v` view and the `outcomes` table.

### Least-privilege permissions

[`iam-policy-lab-17-1.json`](../ch17-data-quality/iam-policy-lab-17-1.json) grants:

- `bedrock:InvokeModel` on the Nova Micro inference profile and on its foundation model in any US Region the profile routes to. `Converse` is authorized by `bedrock:InvokeModel`.
- Athena query actions in one workgroup.
- Glue read access to the ledger database.
- S3 read access to the log and outcome prefixes, and write access to the results prefix.

### Execution

```bash
cd ch17-data-quality
python3 -m pytest -q
python3 profile_corpus.py ./sample --make-sample           # offline; writes 5 synthetic documents
python3 dq_roi.py                                          # Section 17.4
python3 classify_ambiguous.py ./sample/statement.txt       # live: one Nova Micro call
PERIOD=2026-11 LEDGER_DB=finops_ledger WORKGROUP=finops ./run_query_17.sh
```

### Expected output

The output of [`profile_corpus.py`](../ch17-data-quality/profile_corpus.py) is [MEASURED] by running it offline on the synthetic corpus:

```
{"doc": "broken-layer.txt", "route": "classify", "text_quality": 0.206, ...}
{"doc": "statement.txt", "route": "not_invoice", "text_quality": 1.0, ...}
{"a": "inv-001-rescan.txt", "b": "inv-001.txt", "similarity": 1.0, "action": "hold_as_duplicate"}
tokens raw 1,067 clean 331 saved 69.0%
```

The sample is deliberately heavy on terms and conditions. CompanyASaaSProd's production estimate is 23 percent (1,390 of 6,000 tokens).

The classifier output is [SIMULATED OUTPUT]:

```
{"file": "./sample/statement.txt", "label": "statement", "raw": "statement", "input_tokens": 61, "output_tokens": 2}
```

The output of Query 17.1 is [SIMULATED OUTPUT] from DuckDB on the synthetic ledger:

| tenant_id | traces | attempts_per_trace | waste_share | retry_input_tokens_on_success |
|---|---|---|---|---|
| t-longtail | 2,970 | 1.0495 | 0.0442 | 496,698 |
| t-companyd | 495 | 1.0444 | 0.0410 | 72,894 |
| t-companyc | 2,556 | 1.0466 | 0.0384 | 426,666 |
| t-companyb | 5,970 | 1.0397 | 0.0350 | 804,285 |

`waste_share` is the share of extraction tokens spent on traces that did not succeed on the model path. A tenant whose `waste_share` is well above the others is the first place to take a review sample.

### Cost exposure

The offline steps cost nothing. One classifier call costs about USD 0.00006. The Athena query scans one month of the invocation-log table: under 1 GB for CompanyASaaSProd, at USD 5 per TB scanned ([Chapter 7](07-cur2-data-exports-athena.md)).

### Cleanup

```bash
rm -rf ./sample
aws s3 rm s3://<results-bucket>/athena-results/ --recursive --exclude "*" --include "*.csv*"   # optional
```

## 17.7 Verification checklist

- [ ] Each step's named causes fit inside the measured review queue (`failure_budget`).
- [ ] Every content-removing step has a list of protected fields and a first-pass regression test.
- [ ] The non-invoice filter's measured false-reject rate is below its break-even rate.
- [ ] Near-duplicate holds require a matching invoice number as well as high similarity.
- [ ] The classifier's calls carry `feature=dq-classifier`, so their cost does not land on extraction.
- [ ] Savings outside CPSO, such as ERP exception work, are reported separately and not added to CPSO.
- [ ] Query 17.1 has been run per tenant, and the tenant with the highest `waste_share` has been sampled.
