"""Offline test for Lab 1.1 using botocore Stubber. Run: python3 -m pytest ch01-decision -q

The stubbed responses are [SIMULATED OUTPUT]: they mimic the shape of real
Cost Explorer responses so that the script logic is exercised without AWS.
"""
import boto3
from botocore.stub import Stubber

import baseline_cpso


def test_baseline(capsys):
    ce = boto3.client("ce", region_name="us-east-1",
                      aws_access_key_id="x", aws_secret_access_key="x")
    tp = {"Start": "2026-11-01", "End": "2026-12-01"}
    with Stubber(ce) as s:
        s.add_response("get_dimension_values", {
            "DimensionValues": [
                {"Value": "Amazon Bedrock", "Attributes": {}},
                {"Value": "Claude Haiku 4.5 (Amazon Bedrock Edition)", "Attributes": {}},
                {"Value": "Amazon Simple Storage Service", "Attributes": {}},
                {"Value": "Amazon SageMaker", "Attributes": {}},
            ],
            "ReturnSize": 4, "TotalSize": 4},
            {"TimePeriod": tp, "Dimension": "SERVICE"})
        s.add_response("get_cost_and_usage", {
            "ResultsByTime": [{
                "TimePeriod": tp, "Total": {}, "Estimated": False,
                "Groups": [
                    {"Keys": ["Amazon Bedrock"], "Metrics": {"UnblendedCost": {"Amount": "412.50", "Unit": "USD"}}},
                    {"Keys": ["Claude Haiku 4.5 (Amazon Bedrock Edition)"], "Metrics": {"UnblendedCost": {"Amount": "13817.90", "Unit": "USD"}}},
                    {"Keys": ["Amazon SageMaker"], "Metrics": {"UnblendedCost": {"Amount": "2031.11", "Unit": "USD"}}},
                ]}],
            "DimensionValueAttributes": []})
        rc = baseline_cpso.main(["--start", "2026-11-01", "--end", "2026-12-01", "--outcomes", "1162480"], ce=ce)
    out = capsys.readouterr().out
    assert rc == 0
    assert "16,261.51" in out
    assert "0.0140 USD per outcome" in out
    assert "Simple Storage" not in out
