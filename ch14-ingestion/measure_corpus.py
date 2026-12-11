#!/usr/bin/env python3
"""Measure the born-digital page share and duplicate share of a local folder of PDFs.
Chapter 14, Lab 14.1. Reads files only; no AWS calls. Status: [TESTED-OFFLINE]."""
import pathlib
import sys

import page_router


def measure(folder):
    pages = text_pages = docs = 0
    seen, dups = set(), 0
    for f in sorted(pathlib.Path(folder).glob("*.pdf")):
        data = f.read_bytes()
        docs += 1
        h = page_router.content_hash(data)
        if h in seen:
            dups += 1
            continue
        seen.add(h)
        for p in page_router.classify_pages(data):
            pages += 1
            text_pages += p["route"] == "text_layer"
    return {"documents": docs, "duplicate_share": dups / docs if docs else 0,
            "pages": pages, "born_digital_share": text_pages / pages if pages else 0}


if __name__ == "__main__":
    print(measure(sys.argv[1] if len(sys.argv) > 1 else "."))
