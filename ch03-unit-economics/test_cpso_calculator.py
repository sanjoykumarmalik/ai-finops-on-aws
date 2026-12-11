"""Offline tests for the CPSO calculator. Run: python3 -m pytest ch03-unit-economics -q"""
import pathlib, sys
import yaml
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "common"))
from cpso_calculator import evaluate, breakeven_human_rate_delta  # noqa: E402
from pricing_lookup import PriceBook  # noqa: E402

CFG = yaml.safe_load(open(HERE.parent / "common/companyasaasprod_assumptions.yaml"))
PB = PriceBook(CFG["meta"]["pricing_snapshot"])


def test_haiku_attempt_cost_matches_hand_calculation():
    r = evaluate(CFG, "claude-haiku-4-5", PB)
    # 6000 * 1.10/1e6 + 800 * 5.50/1e6 = 0.0066 + 0.0044
    assert abs(r["cost_per_attempt"] - 0.0110) < 1e-9


def test_nova_micro_attempt_cost_matches_hand_calculation():
    r = evaluate(CFG, "nova-micro", PB)
    # 6000 * 0.035/1e6 + 800 * 0.14/1e6
    assert abs(r["cost_per_attempt"] - 0.000322) < 1e-9


def test_cheaper_model_has_higher_cpso_under_book_assumptions():
    base = evaluate(CFG, "claude-haiku-4-5", PB)
    cheap = evaluate(CFG, "nova-micro", PB)
    assert cheap["model_cost"] < base["model_cost"] * 0.05
    assert cheap["cpso"] > base["cpso"] * 2


def test_breakeven_is_small():
    base = evaluate(CFG, "claude-haiku-4-5", PB)
    cheap = evaluate(CFG, "nova-lite", PB)
    be = breakeven_human_rate_delta(base, cheap, CFG)
    assert 0.003 < be < 0.004   # about 0.36 percentage points
