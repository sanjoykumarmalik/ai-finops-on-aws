import pathlib

import boto3
import pytest
import yaml
from botocore.stub import Stubber

import classify_ambiguous
import dq_roi
import dq_steps as d
import profile_corpus
import sqltest
from pricing_lookup import PriceBook
from tiered_prices import Tiers

ROOT = pathlib.Path(__file__).resolve().parent.parent
SQL = pathlib.Path(__file__).resolve().parent / "sql"


def test_profile_holds_rescan_but_keeps_template_twin(tmp_path):
    rows, pairs = profile_corpus.profile(profile_corpus.sample_corpus(tmp_path), threshold=0.5)
    acts = {(p["a"], p["b"]): p["action"] for p in pairs}
    assert acts[("inv-001-rescan.txt", "inv-001.txt")] == "hold_as_duplicate"
    assert acts[("inv-001.txt", "inv-002.txt")] == "template_match_keep"
    by = {r["doc"]: r for r in rows}
    assert by["statement.txt"]["route"] == "not_invoice"
    assert by["broken-layer.txt"]["text_quality"] < 0.85 <= by["inv-001.txt"]["text_quality"]


def test_strip_keeps_payment_terms_once():
    raw = (profile_corpus.HEADER + "\nInvoice number: X1\nSubtotal 1\nAmount due 1\f"
           + profile_corpus.HEADER + "\n" + profile_corpus.TERMS)
    kept, removed = d.strip_boilerplate([d.normalize_ocr_text(x) for x in raw.split("\f")])
    assert kept.count("Payment terms: Net 30") == 1 and "Governing law" not in kept and removed > 0
    assert kept.count(d.normalize_ocr_text(profile_corpus.HEADER)) == 1


def test_roi_reconciles_with_failure_budget_and_cpso():
    cfg = yaml.safe_load(open(ROOT / "common/companyasaasprod_assumptions.yaml"))
    s = dq_roi.summary(cfg, PriceBook(str(ROOT / cfg["meta"]["pricing_snapshot"])), Tiers())
    fb = s["failure_budget"]
    assert fb["named"] <= fb["total_reviews"]
    rows = {r["step"]: r for r in s["rows"]}
    assert rows["strip_naive"]["net"] < 0 < rows["strip_safe"]["net"]
    assert "strip_naive" not in s["adopted"]
    assert s["net_monthly_saving"] == pytest.approx(sum(rows[k]["net"] for k in s["adopted"]))
    assert 0.12 < s["cpso_after"] < s["baseline_cpso"] == pytest.approx(0.1728, abs=5e-4)


def test_classifier_request_is_attributed_and_bounded():
    brt = boto3.client("bedrock-runtime", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
    st = Stubber(brt)
    st.add_response("converse", {
        "output": {"message": {"role": "assistant", "content": [{"text": "Statement."}]}},
        "stopReason": "end_turn", "usage": {"inputTokens": 1490, "outputTokens": 2, "totalTokens": 1492},
        "metrics": {"latencyMs": 210}},
        {"modelId": "us.amazon.nova-micro-v1:0", "system": [{"text": classify_ambiguous.SYSTEM}],
         "messages": [{"role": "user", "content": [{"text": "x" * 6000}]}],
         "inferenceConfig": {"maxTokens": 5, "temperature": 0},
         "requestMetadata": {"app": "companyasaasprod", "tenant_id": "t-companyd", "plan": "starter",
                             "feature": "dq-classifier", "trace_id": "t1"}})
    with st:
        r = classify_ambiguous.classify(brt, "x" * 9000, "t-companyd", "starter", "t1")
    assert r["label"] == "statement" and r["input_tokens"] == 1490


def test_token_waste_query_matches_outcomes():
    con = sqltest.companyasaasprod_db(scale=0.01)
    df = sqltest.run(con, SQL / "17-01-token-waste-by-tenant.sql")
    assert set(df.tenant_id) == {"t-companyb", "t-companyc", "t-companyd", "t-longtail"}
    assert ((df.waste_share > 0) & (df.waste_share < 0.15)).all()
    assert (df.attempts_per_trace.between(1.0, 1.2)).all()
    # traces without a logged attempt are invisible here; traces with logs always have an outcome
    assert (df.traces_without_outcome == 0).all()
