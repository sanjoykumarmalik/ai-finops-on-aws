import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import rag_anatomy as ra
import rag_trace as rt
import snapshot_batch6 as sb
import sqltest

HERE = pathlib.Path(__file__).resolve().parent


def test_prices_from_snapshots():
    p = ra.prices()
    assert p["embed"] * 1e6 == pytest.approx(0.02) and p["rerank"] == pytest.approx(0.002)
    assert p["ocu_hour"] == pytest.approx(0.24) and p["lite_in"] * 1e6 == pytest.approx(0.06)


def test_anatomy_by_hand():
    r = ra.anatomy()
    s = r["stages"]
    assert s["rerank (Rerank 3.5, top 20)"] == pytest.approx(180_000 * 0.002)
    assert s[ra.STORE] == pytest.approx(2 * 0.24 * 730 + ra.vector_gb() * 0.024)
    assert s["generate (Nova Lite)"] == pytest.approx(180_000 * (3050 * 0.06e-6 + 300 * 0.24e-6))
    assert s["guard (Chapter 30 guardrails)"] == pytest.approx(324.0, abs=0.5)     # Chapter 30's figure
    assert r["total"] == pytest.approx(1080, abs=2)                                  # Chapter 5's placeholder
    assert r["cpso"] == pytest.approx(r["total"] / 154_800)


def test_generation_is_not_the_dominant_stage():
    s = ra.anatomy()["stages"]
    assert s["generate (Nova Lite)"] < 0.05 * sum(s.values())
    small, big = ra.anatomy(questions=18_000), ra.anatomy(questions=1_800_000)
    assert small["stages"][ra.STORE] / small["total"] > 0.8 and big["stages"][ra.STORE] / big["total"] < 0.06


def test_snapshot_parser_filters():
    lines = ['"FormatVersion","v1.0"', '"Disclaimer","x"', '"Publication Date","x"', '"Version","20261210021106"',
             '"OfferCode","AmazonS3"', '"SKU","TermType","PriceDescription","StartingRange","EndingRange","Unit","PricePerUnit","usageType"',
             '"A","OnDemand","d","0","Inf","GB-Mo","0.06","Vectors-TimedStorage-ByteHrs"',
             '"B","OnDemand","d","0","Inf","GB-Mo","0.023","TimedStorage-ByteHrs"']
    meta, rows = sb.rows_from(lines, sb.FILTERS["AmazonS3"])
    assert meta["Version"] == "20261210021106" and [r["usagetype"] for r in rows] == ["Vectors-TimedStorage-ByteHrs"]


def test_trace_stubbed():
    art = boto3.client("bedrock-agent-runtime", region_name="us-east-1")
    brt = boto3.client("bedrock-runtime", region_name="us-east-1")
    chunks = [{"content": {"text": f"policy {i}"}} for i in range(5)]
    with Stubber(art) as sa, Stubber(brt) as sr:
        sa.add_response("retrieve", {"retrievalResults": chunks}, {"knowledgeBaseId": "KB12345678", "retrievalQuery": ANY,
                                                                    "retrievalConfiguration": ANY})
        sr.add_response("converse", {"output": {"message": {"role": "assistant", "content": [{"text": "Approve up to 5,000."}]}},
                                     "stopReason": "end_turn", "metrics": {"latencyMs": 800},
                                     "usage": {"inputTokens": 3050, "outputTokens": 120, "totalTokens": 3170}},
                        {"modelId": rt.MODEL, "system": ANY, "messages": ANY, "inferenceConfig": ANY, "requestMetadata": ANY})
        sr.add_response("apply_guardrail", {"action": "NONE", "outputs": [], "assessments": [],
                                            "usage": {"topicPolicyUnits": 0, "contentPolicyUnits": 1, "wordPolicyUnits": 0,
                                                      "sensitiveInformationPolicyUnits": 0,
                                                      "sensitiveInformationPolicyFreeUnits": 0,
                                                      "contextualGroundingPolicyUnits": 12}},
                        {"guardrailIdentifier": "gr1", "guardrailVersion": "1", "source": "OUTPUT", "content": ANY})
        r = rt.trace(art, brt, "KB12345678", "gr1", "1", "t-companyc", "What is the approval limit?")
    assert r == {"reranked_chunks": 5, "rerank_queries": 1, "input_tokens": 3050, "output_tokens": 120,
                 "guardrail_action": "NONE", "grounding_units": 12, "content_units": 1}


def test_query_38_1_stages():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""CREATE TABLE c38 AS SELECT * FROM (VALUES
      ('2026-11','AmazonBedrock','Usage','USE1-NovaLite-input-tokens', 30.0, MAP {'iamPrincipal/feature': 'assistant'}),
      ('2026-11','AmazonES','Usage','USE1-SearchOCU', 175.2, MAP {'resourceTags/feature': 'assistant'}),
      ('2026-11','AmazonES','Usage','USE1-IndexingOCU', 175.2, MAP {'resourceTags/feature': 'assistant'}),
      ('2026-11','AmazonBedrockFoundationModels','Usage','USE1-MP:USE1_search_units-Units', 360.0, MAP {'iamPrincipal/feature': 'assistant'}),
      ('2026-11','AmazonBedrock','Usage','USE1-Guardrail-ContextualGroundingPolicyUnitsConsumed', 216.0, MAP {'iamPrincipal/feature': 'assistant'}),
      ('2026-11','AmazonBedrock','Usage','USE1-NovaLite-input-tokens', 99.0, MAP {'iamPrincipal/feature': 'extraction'}))
      AS v(billing_period, line_item_product_code, line_item_line_item_type, line_item_usage_type, line_item_unblended_cost, tags)""")
    df = sqltest.run(con, HERE / "sql/38-01-rag-cost-by-stage.sql", cur_table="c38").set_index("stage")
    assert df.loc["store (OCU)", "cost_usd"] == pytest.approx(350.4) and df.loc["rerank", "cost_usd"] == 360
    assert df.loc["generate", "cost_usd"] == 30 and df.loc["guard", "cost_usd"] == 216
