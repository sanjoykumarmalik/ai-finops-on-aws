"""Offline tests for the Chapter 5 Athena queries, run on DuckDB.

The synthetic CUR rows are [SIMULATED]: real usage-type strings from the
2026-12-10 AWS Price List snapshot, with made-up usage amounts and costs.
The only dialect translation applied is element_at(map, k) -> map[k]
(Athena's element_at returns the value or NULL; DuckDB's returns a list).

Run: python3 -m pytest ch05-aws-billing -q
"""
import json
import pathlib
import re

import duckdb
import pytest

HERE = pathlib.Path(__file__).resolve().parent
SNAP = json.loads((HERE.parent / "common/pricing/prices-us-east-1-2026-12-10.json").read_text())

EXTRA_USAGE_TYPES = [
    # examples quoted in the Amazon Bedrock user guide CUR page (retrieved 2026-12-10)
    ("AmazonBedrockService", "USE1-openai.gpt-oss-120b-mantle-input-tokens-standard"),
    ("AmazonBedrockService", "USE1-gpt-oss-120b-output-tokens-priority"),
    ("AmazonBedrock", "USE1-Nova2.0Lite-input-tokens-flex"),
    ("AmazonBedrockService", "USE1-Claude4.6Sonnet-input-tokens"),
    ("AmazonBedrockService", "USE1-Claude4.6Sonnet-cache-read-input-token-count"),
    ("AmazonBedrockService", "USE1-Claude4.6Sonnet-output-tokens-cross-region-global"),
]


def load(sql_name, **params):
    sql = (HERE / "sql" / sql_name).read_text()
    for k, v in params.items():
        sql = sql.replace("${" + k + "}", v)
    return re.sub(r"element_at\((\w+),\s*('[^']+')\)", r"\1[\2]", sql)


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect()
    c.execute("""CREATE TABLE cur (
        billing_period VARCHAR, line_item_product_code VARCHAR, product_servicecode VARCHAR,
        line_item_usage_type VARCHAR, line_item_operation VARCHAR, pricing_unit VARCHAR,
        line_item_line_item_type VARCHAR, line_item_line_item_description VARCHAR,
        line_item_resource_id VARCHAR, line_item_usage_amount DOUBLE,
        line_item_unblended_cost DOUBLE, line_item_iam_principal VARCHAR,
        tags MAP(VARCHAR, VARCHAR))""")
    rows = []
    for offer, body in SNAP["offers"].items():
        for i, r in enumerate(body["rows"]):
            rows.append(("2026-11", offer, offer, r["usagetype"], "Invoke", r["unit"], "Usage",
                         r["description"], f"res-{i % 3}", 1000.0, 1.0,
                         "arn:aws:sts::111122223333:assumed-role/companyasaasprod-bedrock-caller/x",
                         {"iamPrincipal/plan": "enterprise", "iamPrincipal/feature": "extraction"}))
    for offer, ut in EXTRA_USAGE_TYPES:
        rows.append(("2026-11", offer, offer, ut, "Invoke", "tokens", "Usage", "", "", 10.0, 1.0,
                     None, {}))
    rows.append(("2026-11", "AmazonS3", "AmazonS3", "TimedStorage-ByteHrs", "", "GB-Mo", "Usage",
                 "", "bucket", 5.0, 9.99, None, {}))
    c.executemany("INSERT INTO cur VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return c


def q(con, name):
    return con.execute(load(name, cur_table="cur", period="2026-11")).fetchdf()


def test_discovery_excludes_unrelated_services(con):
    df = q(con, "05-01-discover-ai-line-items.sql")
    assert "AmazonS3" not in set(df.line_item_product_code)
    assert {"AmazonBedrock", "AmazonBedrockFoundationModels", "AmazonSageMaker"} <= set(df.line_item_product_code)


def test_bedrock_classification(con):
    sql = load("05-02-bedrock-by-model-token-tier.sql", cur_table="cur", period="2026-11")
    # classify row by row to check individual usage types
    per_row = con.execute(sql.replace("SELECT\n  line_item_product_code,", "SELECT\n  line_item_usage_type, line_item_product_code,", 1)
                          .replace("GROUP BY 1, 2, 3, 4, 5, 6", "GROUP BY 1, 2, 3, 4, 5, 6, 7")).fetchdf()
    got = {r.line_item_usage_type: (r.model_hint, r.token_kind, r.tier, r.routing) for r in per_row.itertuples()}
    assert got["USE1-NovaLite-input-tokens-batch"] == ("NovaLite", "input", "batch", "regional_or_geo")
    assert got["USE1-Nova2.0Lite-output-tokens-priority"] == ("Nova2.0Lite", "output", "priority", "regional_or_geo")
    assert got["USE1-Claude4.6Sonnet-cache-read-input-token-count"] == ("Claude4.6Sonnet", "cache_read", "standard", "regional_or_geo")
    assert got["USE1-Claude4.6Sonnet-output-tokens-cross-region-global"][1:] == ("output", "standard", "global")
    assert got["USE1-openai.gpt-oss-120b-mantle-input-tokens-standard"][:2] == ("openai.gpt-oss-120b", "input")
    assert got["USE1-MP:USE1_InputTokenCount_Global_Batch-Units"][1:] == ("input", "batch", "global")
    assert got["USE1-MP:USE1_CacheWriteInputTokenCount-Units"][1] == "cache_write"
    assert got["USE1-Guardrail-ContentPolicyUnitsConsumed"][1] == "guardrail"
    # nothing token-shaped should fall through to 'other'
    others = [k for k, v in got.items() if v[1] == "other"]
    assert others == [], others


def test_sagemaker_families(con):
    df = q(con, "05-03-sagemaker-by-usage-family.sql")
    assert set(df.usage_family) == {"Host", "Train", "Tsform", "AsyncInf"}
    assert "ml.g5.xlarge" in set(df.instance_type)


def test_principal_tags(con):
    df = q(con, "05-04-iam-principal-and-tags.sql")
    top = df.iloc[0]
    assert top.plan == "enterprise" and top.feature == "extraction"
