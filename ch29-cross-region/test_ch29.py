import pathlib

import boto3
import pytest
from botocore.stub import Stubber

import profile_audit as pa
import region_planner as rp
import sqltest
from tiered_prices import BATCH4, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH4)


def test_global_is_about_ten_percent_cheaper():
    for i in (0, 1):
        geo = T.unit(rp.FM, rp.UT["geographic"][i], rp.M)
        glo = T.unit(rp.FM, rp.UT["global"][i], rp.M)
        assert glo == pytest.approx(geo / 1.1)


def test_saving_turns_negative_when_cache_affinity_falls():
    cfg = rp.load()
    base = rp.tenant_rows(T, cfg)
    risk = rp.tenant_rows(T, cfg, global_affinity=0.7)
    assert all(r["saving_if_global"] > 0 for r in base.values())
    assert risk["t-companyb"]["saving_if_global"] < 0
    assert all(r["allowed_now"] == ["geographic"] for r in base.values())


def _p(pid, arns):
    return {"inferenceProfileName": pid, "inferenceProfileArn": f"arn:aws:bedrock:us-east-1:111122223333:inference-profile/{pid}",
            "inferenceProfileId": pid, "status": "ACTIVE", "type": "SYSTEM_DEFINED",
            "models": [{"modelArn": a} for a in arns]}


def test_profile_audit_flags_global_and_paginates():
    br = boto3.client("bedrock", region_name="us-east-1")
    fm = "foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0"
    with Stubber(br) as st:
        st.add_response("list_inference_profiles", {"inferenceProfileSummaries": [
            _p("us.anthropic.claude-haiku-4-5-20251001-v1:0", [f"arn:aws:bedrock:{r}::{fm}" for r in ("us-east-1", "us-east-2", "us-west-2")]),
            _p("eu.anthropic.claude-haiku-4-5-20251001-v1:0", [f"arn:aws:bedrock:eu-west-1::{fm}"])], "nextToken": "n"},
            {"typeEquals": "SYSTEM_DEFINED", "maxResults": 100})
        st.add_response("list_inference_profiles", {"inferenceProfileSummaries": [
            _p("global.anthropic.claude-haiku-4-5-20251001-v1:0", [f"arn:aws:bedrock:::{fm}"])]},
            {"typeEquals": "SYSTEM_DEFINED", "maxResults": 100, "nextToken": "n"})
        out = {r["profile"].split(".")[0]: r for r in pa.audit(br, ["us-east-1", "us-east-2", "us-west-2"])}
    assert set(out) == {"us", "global"}
    assert out["us"]["outside_allowed"] == [] and out["global"]["outside_allowed"] == [pa.GLOBAL]


def test_query_29_1_flags_restricted_global_spend():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""INSERT INTO cur (billing_period, line_item_line_item_type, product_product_family, line_item_usage_type,
                   line_item_usage_amount, line_item_unblended_cost, tags, product)
                   VALUES ('2026-11', 'Usage', 'Amazon Bedrock', 'USE1-MP:USE1_InputTokenCount_Global-Units', 1, 4.0,
                           MAP {'iamPrincipal/plan': 'enterprise'}, MAP {'model': 'Claude Haiku 4.5'}),
                          ('2026-11', 'Usage', 'Amazon Bedrock', 'USE1-MP:USE1_InputTokenCount_Global-Units', 1, 2.0,
                           MAP {'iamPrincipal/plan': 'starter'}, MAP {'model': 'Claude Haiku 4.5'})""")
    df = sqltest.run(con, HERE / "sql/29-01-global-spend-by-plan.sql", restricted_plans="'enterprise', 'growth'")
    v = df[df.residency_violation == 1]
    assert list(v.plan) == ["enterprise"] and v.cost_usd.iloc[0] == 4.0
    assert ((df.plan == "starter") & (df.scope == "global")).any()
    assert df.iloc[0].residency_violation == 1


def test_policies_target_global_only():
    import json
    scp = json.loads((HERE / "scp-deny-global-inference.json").read_text())["Statement"][0]
    assert scp["Effect"] == "Deny" and scp["Condition"]["StringEquals"]["aws:RequestedRegion"] == "unspecified"
    assert scp["Condition"]["ArnLike"]["bedrock:InferenceProfileArn"].endswith("inference-profile/global.*")
    iam = json.loads((HERE / "iam-deny-global-for-restricted-roles.json").read_text())["Statement"]
    assert {s["Resource"] for s in iam} == {"arn:aws:bedrock:*:*:inference-profile/global.*", "arn:aws:bedrock:::foundation-model/*"}


def test_query_29_2_profile_price_mapping():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""INSERT INTO cur (billing_period, line_item_line_item_type, product_product_family, line_item_usage_type,
                   line_item_resource_id, line_item_usage_amount, line_item_unblended_cost)
                   VALUES ('2026-11', 'Usage', 'Amazon Bedrock', 'USE1-MP:USE1_InputTokenCount-Units',
                           'arn:aws:bedrock:us-east-1:111122223333:inference-profile/global.anthropic.claude-haiku-4-5-20251001-v1:0', 1, 1.5)""")
    df = sqltest.run(con, HERE / "sql/29-02-profile-price-mapping.sql")
    bad = df[df.unexpected == 1]
    assert len(bad) == 1 and bad.iloc[0].profile_scope == "global" and bad.iloc[0].billed_rate == "regional"
    geo = df[(df.profile_scope == "geographic")]
    assert list(geo.billed_rate) == ["regional"] and geo.iloc[0].unexpected == 0
    assert "application-profile" in set(df.profile_scope)
