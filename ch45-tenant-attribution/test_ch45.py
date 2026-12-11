import pathlib

import boto3
import pytest
from botocore.stub import ANY, Stubber

import tenant_attribution as ta  # noqa: I001  (sets sys.path for the Chapter 12 and 44 modules)
import ledger_offline
import sqltest
import statement as st

HERE = pathlib.Path(__file__).resolve().parent


def test_reference_totals_conserve_feature_costs():
    tr = ta.truth()
    assert sum(tr["extraction model"].values()) == pytest.approx(12_400)
    assert sum(tr["OCR"].values()) == pytest.approx(2_538)
    assert sum(tr["platform share"].values()) == pytest.approx(sum(ta.al.pool().values()))
    tot = ta.totals(tr)
    assert tot["t-companyc"] / ta.INVOICES["t-companyc"] > 1.4 * tot["t-companyb"] / ta.INVOICES["t-companyb"]


def test_error_falls_with_evidence():
    e = ta.errors()
    worst = {n: max(abs(x) for x in e[n].values()) for n in e}
    assert worst[0] > worst[2] > worst[3] and worst[3] == pytest.approx(ta.UNATTRIBUTED_SHARE)
    assert e[0]["t-companyc"] < -0.2                         # invoice counting hides CompanyC's long invoices
    assert e[1]["t-companyb"] == pytest.approx(e[2]["t-companyb"], abs=0.01)


def test_statement_lines():
    rows, total = ta.statement("t-companyd")
    assert [r[0] for r in rows][0] == "extraction model"
    assert total == pytest.approx(ta.totals(ta.truth())["t-companyd"])


def _db():
    con = sqltest.companyasaasprod_db(scale=0.01)
    ledger_offline.build(con)
    con.execute("""CREATE TABLE td AS SELECT * FROM (VALUES
      ('2026-11','AmazonTextract',NULL,'t-companyb',1260),('2026-11','AmazonTextract',NULL,'t-companyc',850),
      ('2026-11','AmazonTextract',NULL,'t-companyd',80),('2026-11','AmazonTextract',NULL,'t-longtail',540),
      ('2026-11','gateway_requests','extraction','t-companyb',780),('2026-11','gateway_requests','extraction','t-companyc',330),
      ('2026-11','gateway_requests','extraction','t-companyd',60),('2026-11','gateway_requests','extraction','t-longtail',390),
      ('2026-11','gateway_requests','assistant','t-companyb',90),('2026-11','gateway_requests','assistant','t-companyc',200),
      ('2026-11','gateway_requests','assistant','t-companyd',10),('2026-11','gateway_requests','assistant','t-longtail',60))
      AS v(period, product, feature, tenant_id, amount)""")
    con.execute("""CREATE TABLE pa AS SELECT * FROM (VALUES ('2026-11','extraction',0.6),('2026-11','assistant',0.4))
                   AS v(period, feature, share_of_pool)""")
    return con


def test_query_45_1_reconciles_to_cur():
    con = _db()
    df = sqltest.run(con, HERE / "sql/45-01-tenant-statement.sql", tenant_drivers_table="td",
                     platform_alloc_table="pa", platform_products="'AmazonECS', 'AmazonCloudWatch'")
    cur_total = con.execute("SELECT SUM(line_item_unblended_cost) FROM cur WHERE billing_period = '2026-11'").fetchone()[0]
    assert df["cost_usd"].sum() == pytest.approx(cur_total, abs=0.01)
    lines = set(df["line"])
    assert {"platform share", "usage: AmazonTextract", "usage without drivers: AmazonSageMaker"} <= lines
    assert df[df.tenant_id == "excluded: credits and refunds"]["cost_usd"].sum() == pytest.approx(-5.0)


def test_lab_stubbed_publish():
    con = _db()
    df = sqltest.run(con, HERE / "sql/45-01-tenant-statement.sql", tenant_drivers_table="td",
                     platform_alloc_table="pa", platform_products="'AmazonECS', 'AmazonCloudWatch'")
    cur_total = float(df["cost_usd"].sum())
    athena = boto3.client("athena", region_name="us-east-1")
    s3 = boto3.client("s3", region_name="us-east-1")
    rows = [["tenant_id", "line", "cost_usd"]] + [[str(a), str(b), str(c)] for a, b, c in df.itertuples(index=False)]
    with Stubber(athena) as sa, Stubber(s3) as ss:
        sa.add_response("start_query_execution", {"QueryExecutionId": "q1"}, {"QueryString": "SQL", "WorkGroup": "finops"})
        sa.add_response("get_query_execution", {"QueryExecution": {"Status": {"State": "SUCCEEDED"}}},
                        {"QueryExecutionId": "q1"})
        sa.add_response("get_query_results", {"ResultSet": {"Rows": [{"Data": [{"VarCharValue": v} for v in r]}
                                                                     for r in rows]}}, {"QueryExecutionId": "q1"})
        got = st.athena_rows(athena, "SQL", "finops", sleep=lambda s: None)
        texts, diff = st.render(got, "2026-11", cur_total, {"t-companyb": 3000})
        for t in texts:
            ss.add_response("put_object", {}, {"Bucket": "b", "Key": f"tenant-statements/period=2026-11/{t}.txt",
                                               "Body": ANY, "ServerSideEncryption": "aws:kms"})
        keys = st.publish(s3, "b", "2026-11", texts, diff)
    assert len(keys) == 4 and abs(diff) < 0.01 and "cost per successful outcome" in texts["t-companyb"]
    with pytest.raises(ValueError):
        st.publish(s3, "b", "2026-11", texts, 0.5)


def test_render_flags_unreconciled_month():
    rows = [["t-companyb", "model: extraction", "10.00"], ["unattributed", "model: extraction", "0.02"]]
    texts, diff = st.render(rows, "2026-11", 10.50, {})
    assert diff == pytest.approx(-0.48) and "difference -0.48" in texts["t-companyb"] and "unattributed" not in texts
