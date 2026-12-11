import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import s3v_lab
import sqltest
import vector_stores as vs

HERE = pathlib.Path(__file__).resolve().parent
P = vs.prices()


def test_s3_vectors_by_hand():
    bpv = vs.bytes_per_vector()
    assert bpv == 1024 * 4 + 300 + 36
    per_q = 2.5e-6 + 100_000 * bpv / 1e9 * 3.906e-6 + 320_000 * bpv / 1e9 * 1.953e-6
    r = vs.s3_vectors(P, 420_000, 180_000, bpv)
    assert r["per_query"] == pytest.approx(per_q)
    gb = 420_000 * bpv / 1e9
    assert r["usd"] == pytest.approx(gb * 0.06 + gb * 0.03 * 0.20 + 180_000 * per_q)


def test_tiers_apply_per_index():
    bpv = vs.bytes_per_vector()
    one = vs.s3_vectors(P, 4_200_000, 1, bpv)["per_query"]
    split = vs.s3_vectors(P, 4_200_000, 1, bpv, indexes=415)["per_query"]
    assert split < one / 10


def test_fixed_stores_and_managed_kb():
    rows = vs.compare(P)
    assert rows["OpenSearch Serverless classic"]["ocus"] == 2
    assert rows["OpenSearch Serverless classic"]["usd"] == pytest.approx(2 * 0.24 * 730 + 420_000 * vs.bytes_per_vector() / 1e9 * 0.024)
    assert rows["Bedrock Managed Knowledge Base"]["usd"] == pytest.approx(18 * 5 + 180)
    assert rows["Bedrock Managed Knowledge Base"]["with_rerank"] == rows["Bedrock Managed Knowledge Base"]["usd"]
    assert rows["S3 Vectors"]["with_rerank"] == pytest.approx(rows["S3 Vectors"]["usd"] + 360)


def test_formula_39_2_and_sweep():
    s = vs.rerank_breakeven(P)
    assert s == pytest.approx((270 - vs.compare(P)["S3 Vectors"]["usd"]) / 360)
    assert vs.sweep(P, 0.0)[(420_000, 180_000)] == "S3 Vectors"
    assert vs.sweep(P, 1.0)[(420_000, 180_000)] == "Bedrock Managed Knowledge Base"


def test_lab_stubbed():
    s3v = boto3.client("s3vectors", region_name="us-east-1")
    arn = "arn:aws:s3vectors:us-east-1:111122223333:bucket/companyasaasprod-policy-vectors-lab/index/policies"
    vecs = [(f"c{i}", [0.1] * 4, "t-1", "x") for i in range(501)]
    with Stubber(s3v) as st:
        st.add_response("create_vector_bucket", {"vectorBucketArn": "arn:aws:s3vectors:us-east-1:111122223333:bucket/companyasaasprod-policy-vectors-lab"}, {"vectorBucketName": s3v_lab.BUCKET})
        st.add_response("create_index", {"indexArn": arn}, {"vectorBucketName": s3v_lab.BUCKET, "indexName": "policies",
                        "dataType": "float32", "dimension": 4, "distanceMetric": "cosine", "metadataConfiguration": ANY})
        st.add_response("put_vectors", {}, {"vectorBucketName": s3v_lab.BUCKET, "indexName": "policies", "vectors": ANY})
        st.add_response("put_vectors", {}, {"vectorBucketName": s3v_lab.BUCKET, "indexName": "policies", "vectors": ANY})
        st.add_response("query_vectors", {"vectors": [{"key": "c1", "distance": 0.1}], "distanceMetric": "cosine"},
                        {"vectorBucketName": s3v_lab.BUCKET, "indexName": "policies", "topK": 20, "queryVector": ANY,
                         "filter": {"tenant": {"$eq": "t-1"}}, "returnMetadata": True, "returnDistance": True})
        assert s3v_lab.create(s3v, dims=4) == arn
        assert s3v_lab.load(s3v, vecs) == 2
        ticks = iter([1.0, 1.085])
        res, ms = s3v_lab.query(s3v, [0.1] * 4, "t-1", clock=lambda: next(ticks))
    assert res[0]["key"] == "c1" and ms == pytest.approx(85)


def test_query_39_1():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("""CREATE TABLE c39 AS SELECT * FROM (VALUES
      ('2026-11','AmazonES','Usage','USE1-SearchOCU', 175.2, MAP {'resourceTags/feature': 'assistant'}),
      ('2026-11','AmazonS3','Usage','Vectors-Request-Tier3', 0.45, MAP {'resourceTags/feature': 'assistant'}),
      ('2026-11','AmazonS3','Usage','Vectors-TimedStorage-ByteHrs', 0.11, MAP {'resourceTags/feature': 'assistant'}),
      ('2026-11','AmazonS3','Usage','TimedStorage-ByteHrs', 50.0, MAP {'resourceTags/feature': 'assistant'}))
      AS v(billing_period, line_item_product_code, line_item_line_item_type, line_item_usage_type, line_item_unblended_cost, tags)""")
    con.execute("CREATE TABLE q39 AS SELECT * FROM (VALUES ('2026-11','s3-vectors',180000), ('2026-11','opensearch-serverless',180000)) AS v(billing_period, store, queries)")
    df = sqltest.run(con, HERE / "sql/39-01-vector-store-cost-per-query.sql", cur_table="c39", queries_table="q39").set_index("store")
    assert df.loc["s3-vectors", "cost_usd"] == pytest.approx(0.56) and len(df) == 2
    assert df.loc["opensearch-serverless", "usd_per_1k_queries"] == pytest.approx(175.2 / 180, abs=1e-4)
