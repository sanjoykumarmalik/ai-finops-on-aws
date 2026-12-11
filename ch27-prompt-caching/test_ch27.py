import math
import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import cache_planner as cp
import cache_probe
import prompt_builder as pb
import sqltest
from tiered_prices import BATCH4, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH4)
P = cp.prices(T)


def test_breakeven_by_hand():
    assert cp.breakeven(P, "5m") == pytest.approx((1.375 - 1.1) / (1.375 - 0.11))
    assert cp.breakeven(P, "1h") == pytest.approx((2.2 - 1.1) / (2.2 - 0.11))
    # at exactly the break-even hit rate, cached and uncached cost the same
    h = cp.breakeven(P, "1h")
    assert h * P["read"] + (1 - h) * P["write_1h"] == pytest.approx(P["input"])


def test_hit_rate_limits_and_monotonic():
    flat = [1.0] * cp.lt.HOURS
    lam = 600_000 * cp.ATTEMPTS / cp.lt.HOURS / 60
    assert cp.hit_rate(600_000, "5m", 1.0, flat) == pytest.approx(1 - math.exp(-lam * 5))
    assert cp.hit_rate(600_000, "5m", 0.9) <= 0.9
    assert cp.hit_rate(500, "1h") > cp.hit_rate(500, "5m")
    assert cp.hit_rate(50, "5m") < cp.hit_rate(5_000, "5m")


def test_plan_choices():
    _, rows, tot = cp.plan(T)
    assert rows["t-companyb"]["choice"] == "cache 5m" and rows["t-lt411"]["choice"] == "uncached"
    assert any(r["choice"] == "cache 1h" for r in rows.values())
    assert sum(v for k, v in cp.long_tail().items()) == pytest.approx(300_000)
    assert tot["chosen"] < 0.4 * tot["uncached"]


def test_builder_isolation_ttl_and_minimum():
    store = {"t-a": "[tenant:t-a] aliases", "t-b": "[tenant:t-b] aliases [tenant:t-a]", "t-c": "no marker"}
    assert pb.tenant_block("t-a", store, store) == store["t-a"]
    with pytest.raises(pb.TenantContextError):
        pb.tenant_block("t-b", store, store)
    with pytest.raises(pb.TenantContextError):
        pb.tenant_block("t-c", store, store)
    r = pb.build("us.anthropic.claude-haiku-4-5-20251001-v1:0", "S", 1000, "t-a", store["t-a"], 5200, "1h", "DOC")
    assert r["system"][-1] == {"cachePoint": {"type": "default", "ttl": "1h"}} and r["requestMetadata"]["cache"] == "1h"
    short = pb.build("us.anthropic.claude-haiku-4-5-20251001-v1:0", "S", 1000, "t-a", store["t-a"], 2000, "5m", "DOC")
    assert all("cachePoint" not in b for b in short["system"]) and short["requestMetadata"]["cache"] == "none"
    nova = pb.build("us.amazon.nova-lite-v1:0", "S", 800, "t-a", store["t-a"], 400, "1h", "DOC")
    assert nova["system"][-1] == {"cachePoint": {"type": "default"}}          # no ttl for Nova
    same = pb.build("us.anthropic.claude-haiku-4-5-20251001-v1:0", "S", 1000, "t-a", store["t-a"], 5200, "5m", "OTHER DOC")
    assert same["requestMetadata"]["prefix_fp"] == r["requestMetadata"]["prefix_fp"]


def test_probe_reports_write_then_read():
    br = boto3.client("bedrock-runtime", region_name="us-east-1")

    def resp(w, rd):
        return {"output": {"message": {"role": "assistant", "content": [{"text": "{}"}]}}, "stopReason": "end_turn",
                "usage": {"inputTokens": 5, "outputTokens": 3, "totalTokens": 8 + w + rd,
                          "cacheWriteInputTokens": w, "cacheReadInputTokens": rd}, "metrics": {"latencyMs": 500}}
    exp = {"modelId": ANY, "system": ANY, "messages": ANY, "requestMetadata": ANY, "inferenceConfig": ANY}
    with Stubber(br) as st:
        st.add_response("converse", resp(4890, 0), exp)
        st.add_response("converse", resp(0, 4890), exp)
        out = cache_probe.probe(br, "us.anthropic.claude-haiku-4-5-20251001-v1:0", pause=0)
    assert out[0]["cache_write"] == 4890 and out[1]["cache_read"] == 4890


def test_query_27_1_saving_sign():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""UPDATE bedrock_invocations_v SET cache_read_tokens = 6000 WHERE feature = 'extraction' AND tenant_id = 't-companyb'""")
    con.execute("""UPDATE bedrock_invocations_v SET cache_write_tokens = 6000 WHERE feature = 'extraction' AND tenant_id = 't-companyd'""")
    df = sqltest.run(con, HERE / "sql/27-01-cache-by-tenant.sql", p_in="0.0000011", p_read="0.00000011", p_write="0.000001375")
    companyb, companyd = df[df.tenant_id == "t-companyb"], df[df.tenant_id == "t-companyd"]
    assert (companyb.hit_share == 1).all() and (companyb.saving_usd > 0).all()
    assert (companyd.hit_share == 0).all() and (companyd.saving_usd < 0).all()
    assert set(df.tenant_id) == {"t-companyb", "t-companyd"}
