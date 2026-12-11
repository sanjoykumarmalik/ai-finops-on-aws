import pathlib

import pytest
import yaml

import eval_budget as eb
import sqltest
from pricing_lookup import PriceBook

ROOT = pathlib.Path(__file__).resolve().parent.parent
HERE = pathlib.Path(__file__).resolve().parent


def test_sample_sizes_match_textbook_values():
    # 0.60 vs 0.70: the classic Fleiss table gives ~356 per arm at alpha .05, power .8 (no continuity correction)
    assert eb.n_unpaired(0.60, 0.70) == pytest.approx(356, abs=2)
    assert eb.n_paired(0.955, 0.968, 0.03) < eb.n_unpaired(0.955, 0.968)
    with pytest.raises(ValueError):
        eb.n_paired(0.90, 0.95, 0.01)


def test_small_differences_explode():
    assert eb.n_paired(0.955, 0.954, 0.02) > 100 * eb.n_paired(0.955, 0.968, 0.03)


def test_budget_routes_and_costs():
    cfg = yaml.safe_load(open(ROOT / "common/companyasaasprod_assumptions.yaml"))
    prices = PriceBook(str(ROOT / cfg["meta"]["pricing_snapshot"]))
    assert eb.per_invoice(prices, "haiku-batch") == pytest.approx(4610 * 0.55e-6 + 800 * 2.75e-6)
    out = {r["question"][:13]: r for r in eb.main(["--json"])}
    assert out["FT escape rat"]["route"] == "production canary"
    assert out["FT Nova Lite "]["route"] == "offline" and 850 < out["FT Nova Lite "]["total_usd"] < 950
    b = eb.budget(100_000, 500, 3)
    assert b["cap_usd"] == 2000 and b["runs_affordable"] == 4 and b["within"]


def test_experiment_query():
    con = sqltest.companyasaasprod_db()
    for svc, tags, cost in (("AmazonBedrock", "MAP {'resourceTags/experiment': 'exp-22-ft'}", 12.5),
                            ("AmazonSageMaker", "MAP {'resourceTags/experiment': 'exp-22-ft'}", 3.0),
                            ("AmazonBedrock", "MAP {'iamPrincipal/experiment': 'exp-22-fewshot'}", 1.25),
                            ("AmazonBedrock", "MAP {'iamPrincipal/feature': 'evaluation'}", 0.75)):
        con.execute(f"""INSERT INTO cur (billing_period, line_item_product_code, line_item_line_item_type,
                        line_item_usage_start_date, line_item_unblended_cost, tags)
                        VALUES ('2026-11', '{svc}', 'Usage', TIMESTAMP '2026-11-05 10:00:00', {cost}, {tags})""")
    df = sqltest.run(con, HERE / "sql/22-01-experiment-spend.sql")
    got = {(r.experiment, r.service): r.cost for r in df.itertuples()}
    assert got[("exp-22-ft", "AmazonBedrock")] == 12.5 and got[("exp-22-fewshot", "AmazonBedrock")] == 1.25
    assert ("(untagged-eval)", "AmazonBedrock") in got


def test_budget_template_filter():
    t = yaml.safe_load((HERE / "experiment-budget.yaml").read_text().replace("!Sub ", "").replace("!Ref ", ""))
    b = t["Resources"]["ExperimentBudget"]["Properties"]["Budget"]
    assert b["CostFilters"]["TagKeyValue"] == ["user:experiment$${ExperimentId}"]
