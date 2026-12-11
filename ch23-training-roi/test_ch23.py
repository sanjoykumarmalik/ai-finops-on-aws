import math
import pathlib
import sys

import pytest

import sqltest
import training_roi as tr

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "ch12-cost-ledger"))
import ledger_offline  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent


def test_realized_roi_and_payback():
    months = [{"cpso_before": 0.20, "cpso_after": 0.19, "successes": 100_000}] * 3
    r = tr.realized_roi(months, {"training": 1500, "eng": 500})
    assert r["gain_usd"] == pytest.approx(3000) and r["roi"] == pytest.approx(0.5) and r["payback_month"] == 2


def test_interval_is_minimum_of_average_cost():
    o = tr.optimal_interval(1_200_000, 0.05)
    slope = 1_200_000 * tr.C_FAIL * 0.0005
    f = lambda t: tr.RETRAIN_K / t + slope * t / 2  # noqa: E731
    t = o["t_star_months"]
    assert f(t) < f(t * 0.9) and f(t) < f(t * 1.1)
    assert t == pytest.approx(math.sqrt(2 * tr.RETRAIN_K / slope))


def test_trigger_tracks_t_star_and_ignores_noise():
    fp = [0.958 - 0.0005 * m for m in range(13)]
    trig = tr.trigger(1_200_000, fp)
    assert trig["retrain_after_month"] == math.ceil(tr.optimal_interval(1_200_000, 0.05)["t_star_months"])
    flat = tr.trigger(1_200_000, [0.958, 0.959, 0.958, 0.9585, 0.958])
    assert flat["retrain_after_month"] is None


def test_canary_cheaper_than_gold_labels():
    assert tr.canary_exposure(1_200_000, 0.05, 0.001) == pytest.approx(1800)
    assert tr.canary_exposure(1_200_000, 0.05, 0.001) * 3 < 141_629


def test_cpso_by_version_query():
    con = sqltest.companyasaasprod_db(scale=0.01)
    ledger_offline.build(con)
    df = sqltest.run(con, HERE / "sql/23-01-cpso-by-model-version.sql", review_cost="3.00")
    assert len(df.model_version.unique()) == 2            # CompanyB's application profile and the system profile
    assert ((df.model_success_rate > 0.9) & (df.model_success_rate < 1)).all()
    assert ((df.cpso_model_plus_review > 0.01) & (df.cpso_model_plus_review < 0.2)).all()
