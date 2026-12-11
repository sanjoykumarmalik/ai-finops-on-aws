"""Tiered price lookups for the batch3+ snapshots
(common/pricing/batch3-us-east-1-2026-12-10.json).

Monthly volume tiers (Textract pages, S3 storage, Lambda GB-seconds) are applied
in order, as AWS bills them per account per month. Token units are converted to
USD per single token. Status: [TESTED-OFFLINE].
"""
import json
import pathlib

SNAPSHOT = pathlib.Path(__file__).resolve().parent / "pricing/batch3-us-east-1-2026-12-10.json"
BATCH4 = pathlib.Path(__file__).resolve().parent / "pricing/batch4-us-east-1-2026-12-10.json"   # Chapters 24 to 30
BATCH5 = pathlib.Path(__file__).resolve().parent / "pricing/batch5-us-east-1-2026-12-10.json"   # Chapters 31 to 37
BATCH6 = pathlib.Path(__file__).resolve().parent / "pricing/batch6-us-east-1-2026-12-10.json"   # Chapters 38 to 43
BATCH7 = pathlib.Path(__file__).resolve().parent / "pricing/batch7-us-east-1-2026-12-10.json"   # Chapters 44 to 52
PER_UNIT = {"1K tokens": 1_000, "1M tokens": 1_000_000, "TextUnit": 1, "Per 1000 requests": 1_000,
            "1M Input Tokens": 1_000_000, "1M Output Tokens": 1_000_000}


class Tiers:
    def __init__(self, path=SNAPSHOT):
        self.data = json.loads(pathlib.Path(path).read_text())

    def rows(self, offer, usagetype, model=None):
        rows = [r for r in self.data["offers"][offer]["rows"]
                if r["usagetype"] == usagetype and (model is None or r["model"] == model)]
        if not rows:
            raise KeyError(f"{offer}/{usagetype}/{model}")
        return sorted(rows, key=lambda r: float(r["begin_range"]))

    def unit(self, offer, usagetype, model=None):
        """Price of one unit in the first tier (USD per token for token units)."""
        r = self.rows(offer, usagetype, model)[0]
        return r["usd_per_unit"] / PER_UNIT.get(r["unit"], 1)

    def cost(self, offer, usagetype, quantity, model=None, already_used=0.0):
        """Cost of `quantity` units in a month in which `already_used` units were billed before."""
        cost, pos, left = 0.0, already_used, quantity
        for r in self.rows(offer, usagetype, model):
            lo = float(r["begin_range"])
            hi = float("inf") if r["end_range"] == "Inf" else float(r["end_range"])
            if pos >= hi:
                continue
            take = min(left, hi - max(pos, lo))
            if take <= 0:
                continue
            cost += take * r["usd_per_unit"] / PER_UNIT.get(r["unit"], 1)
            left -= take
            pos += take
            if left <= 0:
                break
        return cost

    def version(self, offer):
        return self.data["offers"][offer]["version"]

    def savings_plan(self, offer, plan, usagetype):
        """USD per unit under a Savings Plan (batch5 snapshot); KeyError if the plan does not cover it."""
        return self.data["savings_plans"][offer]["plans"][plan][usagetype]
