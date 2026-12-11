import pathlib
import sys

import boto3
import pytest
from botocore.stub import ANY, Stubber

import mme_lab
import sqltest
import tenant_hosting as th
from tiered_prices import BATCH5, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH5)


def test_tenants_and_costs_by_hand():
    vols = th.tenants()
    assert len(vols) == 415 and vols["t-companyb"] == 600_000
    assert th.dedicated(T, vols)["usd"] == pytest.approx(415 * 0.214 * 730)
    assert th.mme(T, vols, "ml.m7i.xlarge")["usd"] == pytest.approx(2 * 0.242 * 730)


def test_lru_counts_first_loads_and_evictions():
    cold = th.lru_cold_loads(list("abcab" + "c" * 3 + "a"), capacity_models=2)
    # a b c(evict a) a(evict b) b(evict c) c(evict a) c c a(evict b)
    assert sum(cold.values()) == 7 and cold["c"] == 2


def test_all_ic_is_bound_by_reserved_cores():
    n, binding = th.instances_for(415, "ml.m7i.xlarge")
    assert n == 26 and binding == "cores"     # 415 x 0.25 / 4 = 25.9 -> 26
    assert th.instances_for(4, "ml.m7i.xlarge", (0.25, 8000)) == (3, "memory")


def test_ic_attribution_puts_idle_on_platform():
    s = th.ic_attribution(353.0, (8.0, 30000), {"t-companyb": (2, 1.0, 1024, 730), "t-companyd": (1, 0.5, 512, 730)})
    assert s["t-companyb"] == pytest.approx(353 * 2 / 8) and s["t-companyd"] == pytest.approx(353 * 0.5 / 8)
    assert sum(s.values()) == pytest.approx(353.0) and s["platform idle"] > 0


def test_decision_order():
    r = th.main(["--json"])
    assert r["mme_m7i"] < r["tiered"] < r["all_ic"] < r["dedicated"]
    assert r["mme_m7i_cold_per_day"] < r["mme_c7i_cold_per_day"]


def test_mme_lab_and_ic_spec():
    sm = boto3.client("sagemaker", region_name="us-east-1")
    with pytest.raises(ValueError):
        mme_lab.deploy_mme(sm, name="x", image="i", s3_prefix="s3://b/models", role_arn="r", subnets=[], security_groups=[])
    arn = "arn:aws:sagemaker:us-east-1:111122223333:endpoint/companyasaasprod-gl-mme"
    with Stubber(sm) as st:
        st.add_response("create_model", {"ModelArn": "arn:aws:sagemaker:us-east-1:111122223333:model/m"},
                        {"ModelName": "companyasaasprod-gl-mme", "ExecutionRoleArn": ANY, "Tags": mme_lab.TAGS, "VpcConfig": ANY,
                         "PrimaryContainer": {"Image": "i", "Mode": "MultiModel", "ModelDataUrl": "s3://b/models/"}})
        st.add_response("create_endpoint_config", {"EndpointConfigArn": "arn:aws:sagemaker:us-east-1:111122223333:endpoint-config/c"},
                        {"EndpointConfigName": "companyasaasprod-gl-mme", "Tags": mme_lab.TAGS, "ProductionVariants": ANY})
        st.add_response("create_endpoint", {"EndpointArn": arn}, {"EndpointName": "companyasaasprod-gl-mme",
                                                                   "EndpointConfigName": "companyasaasprod-gl-mme", "Tags": mme_lab.TAGS})
        assert mme_lab.deploy_mme(sm, name="companyasaasprod-gl-mme", image="i", s3_prefix="s3://b/models/", role_arn="arn:aws:iam::111122223333:role/companyasaasprod-sagemaker-inference",
                                  subnets=["subnet-1"], security_groups=["sg-1"]) == arn
    spec = mme_lab.ic_spec("ep", "t-companyb", "gl-companyb", cores=1.0, copies=2)
    with Stubber(sm) as st:
        st.add_response("create_inference_component", {"InferenceComponentArn": "arn:aws:sagemaker:us-east-1:111122223333:inference-component/gl-t-companyb"}, spec)
        sm.create_inference_component(**spec)


def test_query_32_1_allocates_by_invocations():
    con = sqltest.companyasaasprod_db(scale=0.002)
    ep = con.execute("""SELECT regexp_extract(line_item_resource_id, '[^/]+$') FROM cur
                        WHERE line_item_product_code='AmazonSageMaker' AND line_item_usage_type LIKE '%-Host:%' LIMIT 1""").fetchone()[0]
    con.execute(f"""CREATE TABLE req AS SELECT * FROM (VALUES
        (DATE '2026-11-03', '{ep}', 't-companyb.tar.gz', 't-companyb', 300, 1),
        (DATE '2026-11-03', '{ep}', 't-companyc.tar.gz', 't-companyc', 100, 4),
        (DATE '2026-12-01', '{ep}', 't-companyc.tar.gz', 't-companyc', 999, 0))
        AS v(day, endpoint, target_model, tenant_id, invocations, cold_loads)""")
    df = sqltest.run(con, HERE / "sql/32-01-mme-cost-by-tenant.sql", requests_table="req")
    assert list(df.tenant_id) == ["t-companyb", "t-companyc"] and df.invocation_share.tolist() == [0.75, 0.25]
    assert df.allocated_usd.iloc[0] == pytest.approx(3 * df.allocated_usd.iloc[1], rel=1e-3)
