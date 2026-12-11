"""Look up unit prices from the book's pricing snapshot.

Used by every calculator in the companion repo so that no price is typed by hand.
Status: [TESTED-OFFLINE] (pure Python, no AWS calls).
"""
import json
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

# Convert Price List units to "USD per single unit"
UNIT_DIVISOR = {
    "1K tokens": 1_000,
    "1M tokens": 1_000_000,
    "Hrs": 1,
    "Terabytes": 1,
    "GB": 1,
    "GB-Mo": 1,
    "TextUnit": 1,
}


class PriceBook:
    def __init__(self, snapshot_path):
        p = pathlib.Path(snapshot_path)
        if not p.is_absolute():
            p = REPO_ROOT / p
        self.path = p
        self.data = json.loads(p.read_text())

    @property
    def stamp(self):
        return (f"{self.data['region']}, AWS Price List index published "
                f"{self.data['price_list_index_publication_date']}, "
                f"retrieved {self.data['retrieved_utc']}")

    def row(self, offer, usagetype, model=None):
        rows = [r for r in self.data["offers"][offer]["rows"]
                if r["usagetype"] == usagetype
                and (model is None or r["model_or_service"] == model)]
        if len(rows) != 1:
            raise KeyError(f"expected 1 price row for {offer}/{model}/{usagetype}, got {len(rows)}")
        return rows[0]

    def per_unit(self, offer, usagetype, model=None):
        """USD per single token / hour / TB, etc."""
        r = self.row(offer, usagetype, model)
        return r["usd_per_unit"] / UNIT_DIVISOR[r["unit"]]

    def per_unit_ref(self, ref):
        return self.per_unit(ref["offer"], ref["usagetype"], ref.get("model"))
