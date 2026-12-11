import pathlib

import pytest

import sqltest
import synthetic_companyasaasprod
import ledger_offline

SQL = pathlib.Path(__file__).resolve().parent / "sql"


@pytest.fixture(scope="module")
def con():
    c = sqltest.companyasaasprod_db(scale=0.01)
    ledger_offline.build(c)
    return c


def bedrock_usage_cost(con):
    return con.execute("""SELECT SUM(line_item_unblended_cost) FROM cur WHERE product_product_family = 'Amazon Bedrock'
                          AND line_item_line_item_type = 'Usage'""").fetchone()[0]


@pytest.mark.parametrize("min_coverage", ["0", "0.99", "0.999", "1.01"])
def test_ledger_sums_to_bill_for_any_threshold(con, min_coverage):
    ledger_offline.build(con, min_coverage=min_coverage)
    total = con.execute("SELECT SUM(ledger_cost) FROM cost_ledger").fetchone()[0]
    assert total == pytest.approx(bedrock_usage_cost(con), rel=1e-9)
    ledger_offline.build(con)


def test_coverage_matches_simulated_log_loss(con):
    df = sqltest.run(con, SQL / "12-03-reconciliation.sql")
    assert (df.ledger_minus_bill.abs() < 0.01).all()
    loss = 1 - (df.token_coverage * df.bill_cost).sum() / df.bill_cost.sum()
    assert loss == pytest.approx(synthetic_companyasaasprod.LOG_LOSS_RATE, abs=0.002)


def test_trace_cost_is_tokens_times_list_rate(con):
    # No discounts in the simulated bill, so the effective rate equals the list price.
    r = con.execute("""SELECT SUM(tokens), SUM(direct_cost) FROM cost_ledger
                       WHERE token_kind = 'input' AND model_key = 'k8x2examplep'""").fetchone()
    assert r[1] / r[0] == pytest.approx(1.10e-6, rel=1e-9)


def test_tenant_cpso_and_retries(con):
    df = sqltest.run(con, SQL / "12-04-tenant-cpso.sql")
    ext = df[df.feature == "extraction"].set_index("tenant_id")
    assert set(ext.index) == {"t-companyb", "t-companyc", "t-companyd", "t-longtail"}
    assert (ext.traces_without_outcome == 0).all()
    assert ext.model_cost_per_success.between(0.010, 0.013).all()
    # A retried invoice costs about twice a first-pass one
    by_status = con.execute("""SELECT o.attempts, AVG(c) FROM (SELECT trace_id, SUM(ledger_cost) c FROM cost_ledger
                               WHERE tenant_id <> 'unattributed' GROUP BY 1) l JOIN outcomes o USING (trace_id)
                               GROUP BY 1 ORDER BY 1""").fetchall()
    assert by_status[1][1] / by_status[0][1] == pytest.approx(2.0, rel=0.1)
