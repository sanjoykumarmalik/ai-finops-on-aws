import pathlib

import pytest

import ch13_data
import ch13_offline
import split_cost_model as scm
import sqltest

HERE = pathlib.Path(__file__).resolve().parent


def test_reproduces_documented_rates():
    # AWS Data Exports guide example: p3.16xlarge, USD 10/h, 8 GPU, 64 vCPU, 488 GB
    rates = scm.unit_rates(scm.Node("p3.16xlarge", 10.0, {"gpu": 8, "vcpu": 64, "memory": 488}))
    assert rates["gpu"] == pytest.approx(0.504, abs=0.001)
    assert rates["vcpu"] == pytest.approx(0.050, abs=0.001)
    assert sum(rates[r] * q for r, q in (("gpu", 8), ("vcpu", 64), ("memory", 488))) == pytest.approx(10.0)


@pytest.mark.parametrize("eval_running", [True, False])
def test_pods_sum_to_node(eval_running):
    node = scm.companyasaasprod_node(eval_running)
    rows, _, _ = scm.split(node)
    assert sum(r["total_cost"] for r in rows) == pytest.approx(node.hourly_cost)


def test_over_request_moves_cost():
    base = {r["pod"]: r for r in scm.split(scm.companyasaasprod_node(False))[0]}
    over = {r["pod"]: r for r in scm.split(scm.companyasaasprod_node(False, reranker_gpu_request=2))[0]}
    assert over["reranker-0"]["split_cost"] > base["reranker-0"]["split_cost"]
    assert over["reranker-0"]["total_cost"] > base["reranker-0"]["total_cost"]


@pytest.fixture(scope="module")
def con():
    return ch13_offline.build(scale=0.01)


def test_category_rules(con):
    cats = ch13_data.load_categories()
    pool = cats["companyasaasprod-cost-pool"]
    assert ch13_data.categorize(pool, {"line_item_product_code": "AmazonBedrockFoundationModels", "tags": {}}) == "direct-model"
    assert ch13_data.categorize(pool, {"line_item_product_code": "AmazonECS",
                                       "tags": {"resourceTags/cost-pool": "shared-platform"}}) == "shared-platform"
    feat = cats["companyasaasprod-feature"]
    assert ch13_data.categorize(feat, {"line_item_product_code": "AmazonTextract",
                                       "line_item_usage_account_id": "111122223333", "tags": {}}) == "extraction"
    assert ch13_data.categorize(feat, {"line_item_product_code": "AmazonS3", "tags": {}}) == "unallocated"
    df = con.execute("""SELECT COUNT(*) FROM cur WHERE line_item_unblended_cost <> 0
                        AND cost_category['companyasaasprod-cost-pool'] = 'unallocated'""").fetchone()
    assert df[0] == 0


def test_split_rows_reconcile(con):
    df = sqltest.run(con, HERE / "sql/13-02-split-check.sql")
    assert df.max_daily_split_minus_parent.max() < 1e-6


def test_namespace_view(con):
    df = sqltest.run(con, HERE / "sql/13-01-eks-split-by-namespace.sql").set_index("namespace")
    assert df.loc["ingest", "feature"] == "extraction"
    assert df.unused_share.between(0, 1).all()


def test_split_charge_conserves_total(con):
    df = sqltest.run(con, HERE / "sql/13-03-cost-pool-with-split-charge.sql")
    assert df.cost_before_split.sum() == pytest.approx(df.cost_after_split.sum(), abs=0.05)
    assert df.set_index("pool").loc["shared-platform", "cost_after_split"] == 0
