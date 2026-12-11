import io

import boto3
import pytest
import yaml
from botocore.stub import ANY, Stubber

import ingestion_cost
import make_sample_invoice
import page_router
from pricing_lookup import PriceBook
from tiered_prices import Tiers

KW = dict(region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")


def test_routing_and_split():
    pdf = make_sample_invoice.sample_pdf()
    p = page_router.plan(pdf)
    assert p["text_pages"] == [1, 2] and p["ocr_pages"] == [3]
    sub = page_router.pdf_of_pages(pdf, p["ocr_pages"])
    from pypdf import PdfReader
    assert len(PdfReader(io.BytesIO(sub)).pages) == 1


def test_cache_hit_skips_everything():
    pdf = make_sample_invoice.sample_pdf()
    s3 = boto3.client("s3", **KW)
    digest = page_router.content_hash(pdf)
    from botocore.response import StreamingBody
    body = b'{"text": "cached"}'
    with Stubber(s3) as s:
        s.add_response("get_object", {"Body": StreamingBody(io.BytesIO(body), len(body))},
                       {"Bucket": "cache", "Key": f"ocr-cache/{digest}.json"})
        p = page_router.plan(pdf, s3, "cache")
    assert p["cache_hit"] and p["ocr_pages"] == []


def test_cache_miss_then_textract_only_scanned_pages():
    pdf = make_sample_invoice.sample_pdf()
    s3, tx = boto3.client("s3", **KW), boto3.client("textract", **KW)
    with Stubber(s3) as s, Stubber(tx) as t:
        s.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
        p = page_router.plan(pdf, s3, "cache")
        s.add_response("put_object", {}, {"Bucket": "stage", "Key": ANY, "Body": ANY,
                                          "ContentType": "application/pdf", "Tagging": ANY})
        t.add_response("start_document_text_detection", {"JobId": "job-1"},
                       {"DocumentLocation": ANY, "ClientRequestToken": p["hash"][:64], "JobTag": "companyasaasprod-extraction"})
        assert page_router.start_ocr(tx, s3, "stage", pdf, p["ocr_pages"], p["hash"]) == "job-1"


def test_tiers_and_placeholder():
    T = Tiers()
    assert T.cost("AmazonTextract", "USE1-AsyncTextPagesProcessed", 1_000_000) == pytest.approx(1500)
    assert T.cost("AmazonTextract", "USE1-AsyncTextPagesProcessed", 2_000_000) == pytest.approx(2100)
    cfg = yaml.safe_load(open(ingestion_cost.HERE.parent / "common/companyasaasprod_assumptions.yaml"))
    rows, inv, pg, base, be = ingestion_cost.report(cfg, PriceBook(cfg["meta"]["pricing_snapshot"]), T)
    r = {x["option"]: x for x in rows}
    assert pg == pytest.approx(2_730_000)
    assert r["A ocr_all"]["doc_per_invoice"] == pytest.approx(2538 / 1.2e6)
    assert r["B route"]["cpso"] < r["A ocr_all"]["cpso"] < r["E claude_pdf"]["cpso"] < r["D bda_custom"]["cpso"]
    assert be > base["human_review_rate"] * 100   # BDA cannot break even on review savings alone


def test_measure_corpus(tmp_path):
    import measure_corpus
    pdf = make_sample_invoice.sample_pdf()
    (tmp_path / "a.pdf").write_bytes(pdf)
    (tmp_path / "b.pdf").write_bytes(pdf)
    m = measure_corpus.measure(tmp_path)
    assert m["duplicate_share"] == 0.5 and m["born_digital_share"] == pytest.approx(2 / 3)
