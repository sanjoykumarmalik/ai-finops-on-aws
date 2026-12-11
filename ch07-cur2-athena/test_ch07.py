"""Offline tests for Chapter 7. Data is [SIMULATED] (common/synthetic_companyasaasprod.py)."""
import pathlib

import boto3
import pytest
from botocore.stub import Stubber

import sqltest
from build_query_statement import build

HERE = pathlib.Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def con():
    return sqltest.companyasaasprod_db()


def test_partition_health(con):
    df = sqltest.run(con, HERE / "sql/07-01-partition-health.sql")
    assert list(df.billing_period) == ["2026-11"]
    assert df.accounts[0] == 2


def test_tag_keys(con):
    df = sqltest.run(con, HERE / "sql/07-02-tag-keys-present.sql")
    keys = set(df.tag_key)
    assert {"iamPrincipal/plan", "resourceTags/tenant", "accountTag/env"} <= keys


def test_tag_coverage_bedrock_full_sagemaker_full(con):
    df = sqltest.run(con, HERE / "sql/07-03-ai-tag-coverage.sql").set_index("line_item_product_code")
    assert df.loc["AmazonBedrockFoundationModels", "coverage"] == 1.0
    assert df.loc["AmazonSageMaker", "coverage"] == 1.0


def test_product_attributes(con):
    df = sqltest.run(con, HERE / "sql/07-04-bedrock-by-product-attributes.sql")
    assert {"Claude Haiku 4.5", "Nova Lite"} <= set(df.model)
    assert set(df.inference_type) == {"input tokens", "output tokens"}


def test_build_query_statement():
    c = boto3.client("bcm-data-exports", region_name="us-east-1",
                     aws_access_key_id="x", aws_secret_access_key="x")
    with Stubber(c) as s:
        s.add_response("get_table", {
            "TableName": "COST_AND_USAGE_REPORT",
            "Schema": [{"Name": "bill_payer_account_id", "Type": "string"},
                       {"Name": "line_item_iam_principal", "Type": "string"},
                       {"Name": "tags", "Type": "map<string,string>"}]},
            {"TableName": "COST_AND_USAGE_REPORT",
             "TableProperties": {"INCLUDE_IAM_PRINCIPAL_DATA": "TRUE"}})
        stmt, cols = build(c, {"INCLUDE_IAM_PRINCIPAL_DATA": "TRUE"})
    assert stmt == ("SELECT bill_payer_account_id, line_item_iam_principal, tags "
                    "FROM COST_AND_USAGE_REPORT")
