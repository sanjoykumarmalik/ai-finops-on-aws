#!/usr/bin/env python3
"""Profile a folder of OCR text files before deciding which cleaning steps to fund.
Chapter 17, Lab 17.1. Runs locally; no AWS calls.

Input: one UTF-8 .txt per document; pages separated by form feed (\\f), which is how
page_router.py (Chapter 14) writes text-layer and OCR output.
Output: per-document routing, token counts before/after normalize+strip, text-layer quality,
and near-duplicate pairs (MinHash similarity >= --threshold, same leading invoice number).

Status: [TESTED-OFFLINE] on the synthetic corpus written by --make-sample.
"""
import argparse
import itertools
import json
import pathlib
import re
import sys

import dq_steps as d

INV_NO = re.compile(r"invoice\s*(?:no\.?|number|#)\s*[:#]?\s*([A-Z0-9\-/]{3,})", re.I)

HEADER = "ACME PAPER SUPPLY LTD  |  VAT GB123456789  |  www.acme-paper.example"
TERMS = "\n".join([
    "TERMS AND CONDITIONS OF SALE",
    "1. Limitation of liability. Our liability is limited to the invoice value.",
    "2. Governing law. These terms are governed by the laws of England.",
    "3. Force majeure. We are not liable for delays beyond our control.",
    "4. Payment terms: Net 30 from invoice date. Early payment discount 2% within 10 days.",
] * 3)


def sample_corpus(folder):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    def inv(no, amount, extra=""):
        body = (f"{HEADER}\nINVOICE\nInvoice number: {no}\nBill to: CompanyD\nPO 4500{no[-3:]}\n"
                f"Qty 10  Unit price {amount/10:.2f}  ....................  {amount:.2f}\n"
                f"Subtotal {amount:.2f}\nTax {amount*0.2:.2f}\nTotal {amount*1.2:.2f}\nAmount due {amount*1.2:.2f}\n"
                f"Due date 2026-12-31{extra}")
        return body + "\f" + HEADER + "\n" + TERMS
    docs = {
        "inv-001.txt": inv("INV-24001", 1000.0),
        "inv-001-rescan.txt": inv("INV-24001", 1000.0).replace("Bill to", "Bill  to").replace("Tax", "Tax "),
        "inv-002.txt": inv("INV-24002", 1000.0),      # same template, different invoice
        "statement.txt": "STATEMENT OF ACCOUNT\nRemittance advice for payments in November.\nBalance 0.00",
        "broken-layer.txt": " ��" * 40 + "\nTotal 12.00",
    }
    for name, text in docs.items():
        (folder / name).write_text(text, encoding="utf-8")
    return sorted(folder.glob("*.txt"))


def profile(paths, threshold=0.90):
    mh, rows, sigs = d.MinHash(), [], {}
    for p in paths:
        raw = pathlib.Path(p).read_text(encoding="utf-8")
        pages = [d.normalize_ocr_text(x) for x in raw.split("\f")]
        kept, _ = d.strip_boilerplate(pages)
        m = INV_NO.search(raw)
        rows.append({"doc": pathlib.Path(p).name, "route": d.route_document(raw),
                     "text_quality": round(min(d.text_layer_quality(x) for x in raw.split("\f")), 3),
                     "tokens_raw": round(d.approx_tokens(raw)), "tokens_clean": round(d.approx_tokens(kept)),
                     "invoice_no": m.group(1) if m else None})
        sigs[rows[-1]["doc"]] = mh.signature(kept)
    by = {r["doc"]: r for r in rows}
    pairs = []
    for a, b in itertools.combinations(sigs, 2):
        sim = d.MinHash.similarity(sigs[a], sigs[b])
        if sim >= threshold:
            same = by[a]["invoice_no"] is not None and by[a]["invoice_no"] == by[b]["invoice_no"]
            pairs.append({"a": a, "b": b, "similarity": round(sim, 3),
                          "action": "hold_as_duplicate" if same else "template_match_keep"})
    return rows, pairs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--make-sample", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.90)
    a = ap.parse_args(argv)
    paths = sample_corpus(a.folder) if a.make_sample else sorted(pathlib.Path(a.folder).glob("*.txt"))
    rows, pairs = profile(paths, a.threshold)
    for r in rows:
        print(json.dumps(r))
    for p in pairs:
        print(json.dumps(p))
    raw, clean = sum(r["tokens_raw"] for r in rows), sum(r["tokens_clean"] for r in rows)
    print(f"tokens raw {raw:,} clean {clean:,} saved {1 - clean / raw:.1%}")


if __name__ == "__main__":
    sys.exit(main())
