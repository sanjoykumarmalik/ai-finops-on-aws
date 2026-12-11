#!/usr/bin/env python3
"""Route invoice pages to the cheapest adequate text source, and never pay
twice for the same document. Chapter 14, Lab 14.1.

  1. Hash the submitted bytes (SHA-256). If s3://<cache-bucket>/ocr-cache/<hash>.json
     exists, reuse it: no OCR, and the caller can reuse the extraction result too.
  2. For each PDF page, read the embedded text layer (pypdf). A page with at least
     MIN_CHARS characters of text is "born digital" and skips OCR.
  3. Pages without a usable text layer are copied into one smaller PDF and sent
     to Amazon Textract asynchronous text detection (StartDocumentTextDetection).
     Textract bills per page processed, so a 3-page invoice with one scanned page
     is billed for one page, not three.

Status: routing and splitting [TESTED-OFFLINE] with generated PDFs; Textract and
S3 calls [TESTED-OFFLINE] with botocore Stubber; live execution [UNTESTED].
Do not route on file extension or producer metadata: scanners write PDFs too.
"""
import argparse
import hashlib
import io
import json

import boto3
from botocore.exceptions import ClientError
from pypdf import PdfReader, PdfWriter

MIN_CHARS = 200          # below this, treat the page as image-only (tune on your corpus)


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def classify_pages(pdf_bytes: bytes, min_chars=MIN_CHARS):
    reader = PdfReader(io.BytesIO(pdf_bytes))
    out = []
    for i, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        out.append({"page": i + 1, "chars": len(text), "route": "text_layer" if len(text) >= min_chars else "ocr",
                     "text": text if len(text) >= min_chars else None})
    return out


def pdf_of_pages(pdf_bytes: bytes, page_numbers):
    reader, writer = PdfReader(io.BytesIO(pdf_bytes)), PdfWriter()
    for n in page_numbers:
        writer.add_page(reader.pages[n - 1])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def cached(s3, bucket, digest):
    try:
        obj = s3.get_object(Bucket=bucket, Key=f"ocr-cache/{digest}.json")
        return json.loads(obj["Body"].read())
    except ClientError as e:
        if e.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        raise


def plan(pdf_bytes, s3=None, cache_bucket=None):
    """Return the routing plan for one submission."""
    digest = content_hash(pdf_bytes)
    if s3 is not None and cache_bucket and (hit := cached(s3, cache_bucket, digest)) is not None:
        return {"hash": digest, "cache_hit": True, "ocr_pages": [], "text_pages": [], "cached": hit}
    pages = classify_pages(pdf_bytes)
    return {"hash": digest, "cache_hit": False,
            "ocr_pages": [p["page"] for p in pages if p["route"] == "ocr"],
            "text_pages": [p["page"] for p in pages if p["route"] == "text_layer"],
            "pages": pages}


def start_ocr(textract, s3, staging_bucket, pdf_bytes, ocr_pages, digest, tags=None):
    """Upload only the pages that need OCR and start asynchronous text detection."""
    key = f"ocr-staging/{digest}.pdf"
    s3.put_object(Bucket=staging_bucket, Key=key, Body=pdf_of_pages(pdf_bytes, ocr_pages),
                  ContentType="application/pdf", Tagging="feature=extraction&cost-pool=data")
    r = textract.start_document_text_detection(
        DocumentLocation={"S3Object": {"Bucket": staging_bucket, "Name": key}},
        ClientRequestToken=digest[:64], JobTag="companyasaasprod-extraction")
    return r["JobId"]


def main():
    ap = argparse.ArgumentParser(description="Plan (and optionally start) OCR for one PDF")
    ap.add_argument("pdf")
    ap.add_argument("--cache-bucket")
    ap.add_argument("--staging-bucket", help="start Textract for the scanned pages (live, costs money)")
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args()
    data = open(a.pdf, "rb").read()
    s3 = boto3.client("s3", region_name=a.region) if (a.cache_bucket or a.staging_bucket) else None
    p = plan(data, s3, a.cache_bucket)
    print(json.dumps({k: v for k, v in p.items() if k != "pages"}, indent=1))
    if a.staging_bucket and p["ocr_pages"]:
        tx = boto3.client("textract", region_name=a.region)
        print("Textract JobId:", start_ocr(tx, s3, a.staging_bucket, data, p["ocr_pages"], p["hash"]))


if __name__ == "__main__":
    main()
