#!/usr/bin/env python3
"""Lab 52.1: the two cheapest non-negotiable controls, configured on CompanyASaaSProd's invoice bucket.

bucket_key_encryption()  default SSE-KMS with the data-class key and S3 Bucket Keys on: same key, about 99% fewer
                         KMS requests (USD 14.26 a month less at CompanyASaaSProd's volume)
invoice_data_events()    a CloudTrail advanced event selector that records S3 object-level events for the invoice
                         bucket only, not for every bucket in the account (USD 1 per million events)
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""


def bucket_key_encryption(s3, bucket, key_arn):
    s3.put_bucket_encryption(Bucket=bucket, ServerSideEncryptionConfiguration={"Rules": [{
        "ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "aws:kms", "KMSMasterKeyID": key_arn},
        "BucketKeyEnabled": True}]})


def invoice_data_events(ct, trail, bucket):
    r = ct.put_event_selectors(TrailName=trail, AdvancedEventSelectors=[
        {"Name": "management events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Management"]}]},
        {"Name": "invoice object events", "FieldSelectors": [
            {"Field": "eventCategory", "Equals": ["Data"]},
            {"Field": "resources.type", "Equals": ["AWS::S3::Object"]},
            {"Field": "resources.ARN", "StartsWith": [f"arn:aws:s3:::{bucket}/"]}]}])
    return [s["Name"] for s in r.get("AdvancedEventSelectors", [])]
