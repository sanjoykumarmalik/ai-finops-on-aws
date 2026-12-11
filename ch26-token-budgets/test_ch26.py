import copy
import json
import pathlib

import boto3
import pytest
from botocore.exceptions import ClientError  # noqa: F401
from botocore.stub import ANY, Stubber

import count_tokens as ct
import extraction_request as er
import sqltest
import token_budget as tb
from tiered_prices import BATCH4, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH4)


def test_lever_values_by_hand():
    v = {x["lever"][:12]: x["usd_month"] for x in tb.lever_values(T)}
    assert v["compact JSON"] == pytest.approx(tb.ATTEMPTS * 240 * 5.5e-6)
    assert v["schema enfor"] == pytest.approx(tb.ATTEMPTS * 380 * 1.1e-6)
    assert sum(tb.EXTRACTION["input"].values()) == 4610


def test_quota_formula_and_max_tokens():
    q = tb.rpm_under_quota(2_000_000, 4610, 4096, 800, 5)
    assert q["at_start"] == pytest.approx(2_000_000 / 8706) and q["settled"] == pytest.approx(2_000_000 / 8610)
    s = tb.output_sample()
    k = tb.choose_max_tokens(s, target=0.001)
    assert k["truncation_rate"] <= 0.001 and k["max_tokens"] % 50 == 0
    assert tb.choose_max_tokens(s, target=0.01)["max_tokens"] < k["max_tokens"]


def test_schema_lint_catches_documented_limits():
    assert er.lint_schema(er.SCHEMA) == []
    bad = copy.deepcopy(er.SCHEMA)
    bad["properties"]["lines"]["items"].pop("additionalProperties")
    bad["properties"]["total"]["minimum"] = 0
    for i in range(10):
        bad["properties"][f"x{i}"] = {"type": "string"}
    p = er.lint_schema(bad)
    assert any("additionalProperties" in x for x in p) and any("minimum" in x for x in p)
    assert any("optional properties" in x for x in p)


def _resp(text, stop="end_turn", o=560):
    return {"output": {"message": {"role": "assistant", "content": [{"text": text}]}}, "stopReason": stop,
            "usage": {"inputTokens": 4230, "outputTokens": o, "totalTokens": 4230 + o}, "metrics": {"latencyMs": 800}}


def test_truncation_retries_once_with_double_cap_and_effort_only_where_supported():
    br = boto3.client("bedrock-runtime", region_name="us-east-1")
    doc = {"supplier": "S", "invoice_number": "1", "invoice_date": "2026-11-02", "currency": "USD", "total": 1, "lines": []}
    exp = {"modelId": "us.anthropic.claude-haiku-5-5", "system": ANY, "messages": ANY, "inferenceConfig": ANY,
           "outputConfig": ANY}
    with Stubber(br) as st:
        st.add_response("converse", _resp('{"supplier": "S", "lin', "max_tokens", 1300), exp)
        st.add_response("converse", _resp(json.dumps(doc)), exp)
        out, usages, trunc = er.extract(br, "us.anthropic.claude-haiku-5-5", "INVOICE", 1300, effort="low")
    assert out == doc and trunc == 1 and len(usages) == 2
    assert er.request("us.anthropic.claude-haiku-5-5", "x", 1300, "low")["outputConfig"]["effort"] == "low"
    assert "effort" not in er.request("us.anthropic.claude-haiku-4-5-20251001-v1:0", "x", 1300, "low")["outputConfig"]
    assert er.request("m", "x", 2600)["inferenceConfig"]["maxTokens"] == 2600


def test_count_tokens_factors_and_unsupported_model():
    br = boto3.client("bedrock-runtime", region_name="us-east-1")
    with Stubber(br) as st:
        st.add_response("count_tokens", {"inputTokens": 4610}, {"modelId": ct.MODELS["claude-haiku-4-5"], "input": ANY})
        st.add_client_error("count_tokens", "ValidationException", "not supported",
                            expected_params={"modelId": ct.MODELS["claude-haiku-5-5"], "input": ANY})
        st.add_response("count_tokens", {"inputTokens": 4380}, {"modelId": ct.MODELS["nova-lite"], "input": ANY})
        f = ct.factors(br, "sys", "prompt")
    assert f["claude-haiku-4-5"]["factor_vs_haiku_4_5"] == 1.0
    assert f["nova-lite"]["factor_vs_haiku_4_5"] == pytest.approx(0.95, abs=0.001)
    assert f["claude-haiku-5-5"]["error"] == "ValidationException" and f["claude-haiku-5-5"]["factor_vs_haiku_4_5"] is None


def test_query_26_1_budget_compliance():
    con = sqltest.companyasaasprod_db(scale=0.002)
    df = sqltest.run(con, HERE / "sql/26-01-token-budget-compliance.sql", p_in="0.0000011", p_out="0.0000055").set_index("feature")
    ex = df.loc["extraction"]
    assert ex.share_over_input > 0.9                      # the simulated logs still carry Chapter 3's 6,000-token prompt
    assert 0 < ex.share_over_output < 0.3 and 0 < ex.over_budget_cost_share < 0.3
    assert set(df.index) == {"extraction", "assistant"}
