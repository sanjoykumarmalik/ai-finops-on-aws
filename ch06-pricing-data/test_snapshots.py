"""Run: python3 -m pytest ch06-pricing-data -q"""
import copy
import json
import pathlib

import diff_snapshots

SNAP = json.loads((pathlib.Path(__file__).resolve().parent.parent /
                   "common/pricing/prices-us-east-1-2026-12-10.json").read_text())


def test_snapshot_has_provenance():
    assert SNAP["region"] == "us-east-1"
    assert SNAP["price_list_index_publication_date"].startswith("2026-12-10")
    for body in SNAP["offers"].values():
        assert body["version_url"].startswith("https://pricing.us-east-1.amazonaws.com/offers/")


def test_known_prices():
    rows = {(r["usagetype"], r["model_or_service"]): r for b in SNAP["offers"].values() for r in b["rows"]}
    assert rows[("USE1-NovaMicro-input-tokens", "Nova Micro")]["usd_per_unit"] == 0.000035
    assert rows[("USE1-MP:USE1_OutputTokenCount-Units", "Claude Haiku 4.5")]["usd_per_unit"] == 5.5
    assert rows[("USE1-Host:ml.g5.xlarge", "Amazon SageMaker")]["usd_per_unit"] == 1.408


def test_diff_detects_change():
    new = copy.deepcopy(SNAP)
    new["offers"]["AmazonBedrock"]["rows"][0]["usd_per_unit"] *= 0.8
    added, removed, changed = diff_snapshots.diff(SNAP, new)
    assert not added and not removed and len(changed) == 1


def test_diff_identity():
    assert diff_snapshots.diff(SNAP, SNAP) == ([], [], [])
