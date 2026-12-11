"""Data-quality steps that run before CompanyASaaSProd spends model tokens. Chapter 17.

  normalize_ocr_text   collapse whitespace and OCR noise
  strip_boilerplate    drop repeated page headers/footers and terms-and-conditions pages,
                       but keep payment-terms lines that the extraction schema needs
  invoice_score        cheap keyword score; ambiguous documents go to a small classifier
  MinHash              near-duplicate detection on OCR text (re-scans, re-exports)

Pure Python, no dependencies. Status: [TESTED-OFFLINE] on synthetic text.
Tune every threshold on your own labelled sample (Chapter 22) before trusting it.
"""
import hashlib
import re
from collections import Counter

INVOICE_TERMS = ("invoice", "inv no", "invoice number", "bill to", "amount due", "total", "tax", "due date",
                 "remit", "po ", "purchase order", "qty", "unit price", "subtotal")
NON_INVOICE_TERMS = ("statement of account", "remittance advice", "payment confirmation", "newsletter",
                     "unsubscribe", "quotation", "credit memo request", "delivery note")
TC_MARKERS = ("terms and conditions", "general conditions of sale", "limitation of liability",
              "governing law", "force majeure", "warranty disclaimer")
KEEP_LINE = re.compile(r"(payment terms|net \d+|due (date|within)|early payment discount)", re.I)


def normalize_ocr_text(text):
    text = text.replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"[._\-=]{4,}", " ", text)           # dot leaders, rules
    text = re.sub(r"\n\s*\n+", "\n", text)
    return "\n".join(ln.strip() for ln in text.splitlines() if ln.strip())


def strip_boilerplate(pages):
    """pages: list of page texts. Returns (kept_text, removed_chars)."""
    lines_per_page = [p.splitlines() for p in pages]
    counts = Counter(ln for lines in lines_per_page for ln in set(lines))
    repeated = {ln for ln, c in counts.items() if c >= max(2, len(pages)) and len(pages) > 1}
    kept, removed = [], 0
    for lines in lines_per_page:
        page = "\n".join(lines).lower()
        tc_hits = sum(page.count(m) for m in TC_MARKERS)
        if tc_hits >= 2 and not any(t in page for t in ("subtotal", "amount due")):
            keep = [ln for ln in lines if KEEP_LINE.search(ln) and ln not in kept]
            keep = list(dict.fromkeys(keep))
            removed += sum(len(ln) for ln in lines) - sum(len(ln) for ln in keep)
            kept.extend(keep)
            continue
        for ln in lines:
            if ln in repeated and kept.count(ln) >= 1:
                removed += len(ln)
            else:
                kept.append(ln)
    return "\n".join(kept), removed


def invoice_score(text):
    t = text.lower()
    pos = sum(1 for k in INVOICE_TERMS if k in t)
    neg = sum(3 for k in NON_INVOICE_TERMS if k in t)
    return pos - neg


def route_document(text, accept=5, reject=0):
    s = invoice_score(text)
    return "invoice" if s >= accept else "not_invoice" if s <= reject else "classify"


class MinHash:
    def __init__(self, num_perm=64, shingle=5):
        self.num_perm, self.k = num_perm, shingle

    def signature(self, text):
        words = re.findall(r"\w+", text.lower())
        shingles = {" ".join(words[i:i + self.k]) for i in range(max(1, len(words) - self.k + 1))}
        sig = []
        for seed in range(self.num_perm):
            salt = seed.to_bytes(4, "big")
            sig.append(min(int.from_bytes(hashlib.blake2b(salt + s.encode(), digest_size=8).digest(), "big")
                           for s in shingles))
        return sig

    @staticmethod
    def similarity(a, b):
        return sum(x == y for x, y in zip(a, b)) / len(a)


def approx_tokens(text, chars_per_token=4.0):
    return len(text) / chars_per_token


def text_layer_quality(text):
    """Share of characters that look like real text. Broken font encodings in born-digital
    PDFs produce private-use glyphs, replacement characters or long runs of symbols.
    Pages under 0.85 go to OCR instead of the text layer (threshold [ILLUSTRATIVE])."""
    if not text:
        return 0.0
    good = sum(1 for ch in text if ch.isascii() and (ch.isalnum() or ch in " .,:;-/$%#()&\n'\"@") or ch in "€£äöüéèàçñß")
    return good / len(text)
