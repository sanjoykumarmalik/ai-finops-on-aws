import pathlib

import boto3
import pytest
from botocore.stub import Stubber

import security_costs as sc
import metadata_guard as mg
import lab_controls as lc
import sqltest

HERE = pathlib.Path(__file__).resolve().parent
KEY = "arn:aws:kms:us-east-1:111122223333:key/1234abcd-12ab-34cd-56ef-1234567890ab"
ALLOWED = ("'accountTag/env', 'resourceTags/app', 'resourceTags/feature', 'resourceTags/tenant', 'resourceTags/plan', "
           "'resourceTags/cost-pool', 'iamPrincipal/feature', 'iamPrincipal/plan', 'iamPrincipal/tenant'")


def test_prices_and_formulas():
    assert sc.kms(4, 0) == pytest.approx(12.0)                     # 4 keys x 3 billed versions x USD 1
    assert sc.kms(4, 4.8e6, bucket_keys=False) - sc.kms(4, 4.8e6) == pytest.approx(14.256)
    assert sc.comprehend("DetectPiiEntities", 1_408_800) == pytest.approx(422.64)
    assert sc.CONTROLS["CloudTrail S3 data events on the invoice bucket"][0] == pytest.approx(4.80)


def test_classification():
    c = {n: sc.classify(n) for n in sc.CONTROLS}
    assert c["US-geography inference for Starter tenants (Chapter 29)"] == "non-negotiable"
    assert c["KMS key per tenant, all tenants"] == "reject" and c["KMS key for CompanyB only (contract)"] == "absorbed"
    assert c["Comprehend DetectPiiEntities on all attribution metadata"] == "reject"
    total, funded = sc.totals()
    assert total == pytest.approx(1_412.02, abs=0.01) and len(funded) == 9


def test_metadata_guard():
    assert mg.validate({"tenant_id": "t-companyb", "feature": "extraction", "plan": "enterprise",
                        "trace_id": "1-20261101-t-companyb-000000"}) == []
    p = mg.validate({"tenant_id": "ana@companyb.example", "supplier": "Acme", "decision_id": "D-2026-031",
                     "feature": "invoice 400012345678"})
    assert p == ["tenant_id: looks like personal or account data", "key not allowed: supplier",
                 "feature: looks like personal or account data"]


def test_query_52_1():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("CREATE TABLE c52 AS SELECT * FROM cur")
    con.execute("INSERT INTO c52 SELECT * REPLACE (MAP {'resourceTags/owner': 'ana@companyb.example', "
                "'resourceTags/invoice': 'INV-400012345678'} AS tags, "
                "'arn:aws:sts::222233334444:assumed-role/analyst/ana@companyb.example' AS line_item_iam_principal) "
                "FROM cur LIMIT 3")
    df = sqltest.run(con, HERE / "sql/52-01-metadata-hygiene.sql", cur_table="c52", allowed_keys=ALLOWED)
    f = set(zip(df["finding"], df["item"]))
    assert ("tag value has @", "resourceTags/owner") in f and ("tag value has 9+ digits", "resourceTags/invoice") in f
    assert ("tag key not allowed", "resourceTags/owner") in f
    assert ("principal session name has @", "line_item_iam_principal") in f
    assert not any(i.startswith("iamPrincipal/") for _, i in f)


def test_bucket_key_stubbed():
    s3 = boto3.client("s3", region_name="us-east-1")
    with Stubber(s3) as s:
        s.add_response("put_bucket_encryption", {}, {"Bucket": "companyasaasprod-invoices-111122223333",
            "ServerSideEncryptionConfiguration": {"Rules": [{"ApplyServerSideEncryptionByDefault": {
                "SSEAlgorithm": "aws:kms", "KMSMasterKeyID": KEY}, "BucketKeyEnabled": True}]}})
        lc.bucket_key_encryption(s3, "companyasaasprod-invoices-111122223333", KEY)


def test_data_events_stubbed():
    ct = boto3.client("cloudtrail", region_name="us-east-1")
    with Stubber(ct) as s:
        s.add_response("put_event_selectors", {"AdvancedEventSelectors": [
            {"Name": "management events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Management"]}]},
            {"Name": "invoice object events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Data"]}]}]})
        names = lc.invoice_data_events(ct, "companyasaasprod-audit", "companyasaasprod-invoices-111122223333")
    assert names == ["management events", "invoice object events"]
