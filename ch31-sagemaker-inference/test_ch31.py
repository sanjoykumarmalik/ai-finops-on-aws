import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import deploy_serverless as ds
import inference_options as io_
import snapshot_batch5 as sb
import sqltest
from tiered_prices import BATCH5, Tiers

HERE = pathlib.Path(__file__).resolve().parent
T = Tiers(BATCH5)


def test_prices_from_snapshot():
    assert io_.hourly(T, "Host", "ml.g6.xlarge") == pytest.approx(1.1267)
    assert io_.hourly(T, "Host", "ml.c7i.xlarge") == pytest.approx(0.214)
    assert io_.per_second_serverless(T, 2) == pytest.approx(0.00004)
    assert T.unit("AmazonSageMaker", "USE1-Hst:Data-Bytes-In") == pytest.approx(0.016)


def test_gl_options_by_hand():
    rows, v_star, conc = io_.gl_options(T)
    data = 1.2e6 * 7 / 1048576 * 0.016
    assert rows["real-time 2 x ml.c7i.xlarge"] == pytest.approx(2 * 0.214 * 730 + data)
    assert rows["serverless 2 GB"] == pytest.approx(1.2e6 * 0.040 * 0.00004 + data)
    assert rows["asynchronous 1 x ml.c7i.xlarge"] == pytest.approx(730 * 0.214 + data)   # traffic never stops
    assert v_star == pytest.approx(2 * 0.214 * 730 / (0.040 * 0.00004), rel=1e-6) and conc < 1


def test_async_scales_to_zero_on_sparse_traffic():
    sparse = {**io_.ml.SERVICES["gl-classifier"], "requests": 500}
    r = io_.asynchronous(T, sparse, "ml.c7i.xlarge")
    assert r["hours_up"] < 300
    assert io_.batch_transform(T, 3_600_000, "ml.c7i.xlarge", 12)["hours"] == pytest.approx(3.0 + 0.1)


def test_reranker_slo_filter():
    rr = io_.reranker_options(T)
    assert rr["real-time 2 x ml.inf2.xlarge"][1] and not rr["serverless 6 GB (CPU only)"][1]
    assert not rr["real-time 2 x ml.c7i.xlarge"][1]


def test_deploy_serverless_validates_and_tags():
    sm = boto3.client("sagemaker", region_name="us-east-1")
    with pytest.raises(ValueError):
        ds.deploy(sm, name="x", image="i", model_data="s3://b/m", role_arn="r", memory_mb=2500)
    with pytest.raises(ValueError):
        ds.deploy(sm, name="x", image="i", model_data="s3://b/m", role_arn="r", max_concurrency=2, provisioned=3)
    arn = "arn:aws:sagemaker:us-east-1:111122223333:endpoint/companyasaasprod-gl-serverless"
    with Stubber(sm) as st:
        st.add_response("create_model", {"ModelArn": "arn:aws:sagemaker:us-east-1:111122223333:model/m"},
                        {"ModelName": "companyasaasprod-gl-serverless", "ExecutionRoleArn": ANY, "PrimaryContainer": ANY, "Tags": ds.TAGS})
        st.add_response("create_endpoint_config", {"EndpointConfigArn": "arn:aws:sagemaker:us-east-1:111122223333:endpoint-config/c"},
                        {"EndpointConfigName": "companyasaasprod-gl-serverless", "Tags": ds.TAGS, "ProductionVariants": [
                            {"VariantName": "AllTraffic", "ModelName": "companyasaasprod-gl-serverless",
                             "ServerlessConfig": {"MemorySizeInMB": 2048, "MaxConcurrency": 5, "ProvisionedConcurrency": 1}}]})
        st.add_response("create_endpoint", {"EndpointArn": arn},
                        {"EndpointName": "companyasaasprod-gl-serverless", "EndpointConfigName": "companyasaasprod-gl-serverless", "Tags": ds.TAGS})
        got = ds.deploy(sm, name="companyasaasprod-gl-serverless", image="i", model_data="s3://b/m",
                        role_arn="arn:aws:iam::111122223333:role/companyasaasprod-sagemaker-inference", provisioned=1)
    assert got == arn


def test_snapshot_filters_and_query_31_1():
    lines = iter(['"FormatVersion","v1.0"', '"Disclaimer","x"', '"Publication Date","2026-12-09T01:57:36Z"',
                  '"Version","20261209015736"', '"OfferCode","AmazonSageMaker"',
                  '"SKU","TermType","PriceDescription","StartingRange","EndingRange","Unit","PricePerUnit","usageType","Instance Type"',
                  '"A","OnDemand","h","0","Inf","Hrs","0.214","USE1-Host:ml.c7i.xlarge","ml.c7i.xlarge"',
                  '"B","OnDemand","h","0","Inf","Hrs","9.9","USE1-Host:ml.p5.48xlarge","ml.p5.48xlarge"',
                  '"C","OnDemand","s","0","Inf","seconds","0.00004","USE1-ServerlessInf:Mem-2GB",""'])
    meta, rows = sb.sm_rows(lines)
    assert meta["Version"] == "20261209015736" and [r["usagetype"] for r in rows] == ["USE1-Host:ml.c7i.xlarge", "USE1-ServerlessInf:Mem-2GB"]
    con = sqltest.companyasaasprod_db(scale=0.002)
    df = sqltest.run(con, HERE / "sql/31-01-sagemaker-hosting-by-option.sql")
    assert list(df.hosting_option) == ["real-time"] and df.instance_or_size.iloc[0] == "ml.g6.xlarge"
