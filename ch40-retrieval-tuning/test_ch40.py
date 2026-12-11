import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import eval_retrieval as er
import retrieval_tuning as rt  # noqa: I001  (adds ch38 and ch39 to sys.path)
import rag_anatomy as ra
import sqltest

HERE = pathlib.Path(__file__).resolve().parent


def test_simulation_is_deterministic_and_calibrated():
    a, b = rt.simulate(512, 5, "all"), rt.simulate(512, 5, "all")
    assert a == b and 0.85 < a["quality"] < 0.88          # the Chapter 38 baseline (0.86 measured)
    assert rt.simulate(512, 5, "none")["rerank_share"] == 0 and rt.simulate(512, 5, "all")["rerank_share"] == 1


def test_quality_moves_the_right_way():
    assert rt.simulate(256, 8, "none")["quality"] > rt.simulate(256, 3, "none")["quality"]
    assert rt.simulate(512, 3, "all")["quality"] > rt.simulate(512, 3, "none")["quality"]
    g = rt.simulate(512, 5, "gated")
    assert 0.5 < g["rerank_share"] < 0.8


def test_cost_formula_40_1():
    p = ra.prices()
    c = rt.cost_per_question(p, 512, 5, 1.0, 7e-6)
    gen = (450 + 40 + 2560) * p["lite_in"] + 300 * p["lite_out"]
    assert c == pytest.approx(7e-6 + 40 * p["embed"] + 0.002 + gen + ra.guard_per_question(p, 5, 512))
    assert rt.cost_per_question(p, 256, 3, 0, 7e-6) < rt.cost_per_question(p, 512, 5, 0, 7e-6)


def test_grid_decision():
    rows = rt.grid()
    ok = sorted((r for r in rows if r["meets_slo"]), key=lambda r: r["cpso"])
    best = ok[0]
    assert (best["chunk"], best["k"], best["rerank"]) == (256, 8, "none")
    base = next(r for r in rows if (r["chunk"], r["k"], r["rerank"]) == (512, 5, "all"))
    assert best["cpso"] < 0.5 * base["cpso"]
    smallest = min(ok, key=lambda r: (r["context_tokens"], r["cpso"]))
    assert smallest["context_tokens"] == 768 and smallest["cpso"] > best["cpso"]


def test_eval_retrieval_stubbed():
    art = boto3.client("bedrock-agent-runtime", region_name="us-east-1")
    labeled = [{"question": "q1", "tenant": "t-1", "chunk_ids": ["a"]}, {"question": "q2", "tenant": "t-1", "chunk_ids": ["b", "c"]}]
    res = lambda ids: {"retrievalResults": [{"content": {"text": i}, "metadata": {"x-amz-bedrock-kb-chunk-id": i}} for i in ids]}  # noqa: E731
    with Stubber(art) as st:
        st.add_response("retrieve", res(["a", "x", "y"]), {"knowledgeBaseId": "KB12345678", "retrievalQuery": ANY,
                                                           "retrievalConfiguration": er.config_request(3, True, "t-1")})
        st.add_response("retrieve", res(["b", "x", "y"]), {"knowledgeBaseId": "KB12345678", "retrievalQuery": ANY,
                                                           "retrievalConfiguration": ANY})
        assert er.hit_rate(art, "KB12345678", labeled, 3, True) == 0.5
    assert er.config_request(5, False, "t-1")["vectorSearchConfiguration"]["numberOfResults"] == 5
    assert er.run_cost(500, [(3, False), (3, True)]) == pytest.approx(500 * 7e-6 * 2 + 500 * 0.002)


def test_query_40_1():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""CREATE TABLE ans AS SELECT * FROM (VALUES
      (DATE '2026-11-02', 'k5-512-rerank', 9000, 7830, 27450000, 2700000, 9000, 108000),
      (DATE '2026-11-02', 'k8-256-none',   9000, 7860, 22410000, 2700000, 0,    81000))
      AS v(day, config, questions, answered, input_tokens, output_tokens, rerank_calls, grounding_units)""")
    df = sqltest.run(con, HERE / "sql/40-01-canary-quality-and-cost.sql", answers_table="ans", in_price="0.00000006",
                     out_price="0.00000024", rerank_price="0.002", grounding_price="0.0001", per_question_fixed="0.000007")
    assert list(df.config) == ["k8-256-none", "k5-512-rerank"]
    assert df.answer_quality.iloc[0] == pytest.approx(7860 / 9000, abs=1e-4)
