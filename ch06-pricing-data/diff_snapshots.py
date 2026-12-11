#!/usr/bin/env python3
"""Compare two pricing snapshots and report added, removed and changed prices.

Chapter 6, Lab 6.2. Run it after every new snapshot; commit both the snapshot
and this report so that every estimate in your repository can be traced to a
dated price.

Status: [TESTED-OFFLINE] (test_snapshots.py).

Usage: python3 diff_snapshots.py OLD.json NEW.json
Exit code 0 = no change, 3 = prices changed (useful in CI).
"""
import json
import sys


def keyed(snapshot):
    out = {}
    for offer, body in snapshot["offers"].items():
        for r in body["rows"]:
            out[(offer, r["model_or_service"], r["usagetype"], str(r["begin_range"]))] = (r["usd_per_unit"], r["unit"])
    return out


def diff(old, new):
    a, b = keyed(old), keyed(new)
    added = sorted(set(b) - set(a))
    removed = sorted(set(a) - set(b))
    changed = sorted(k for k in set(a) & set(b) if a[k] != b[k])
    return added, removed, [(k, a[k], b[k]) for k in changed]


def main(argv):
    old, new = (json.load(open(p)) for p in argv[1:3])
    added, removed, changed = diff(old, new)
    print(f"old: {old['price_list_index_publication_date']}  new: {new['price_list_index_publication_date']}  region: {new['region']}")
    for k in added:
        print("ADDED   ", *k[:3])
    for k in removed:
        print("REMOVED ", *k[:3])
    for k, (p0, u0), (p1, u1) in changed:
        pct = (p1 / p0 - 1) * 100 if p0 else float("inf")
        print(f"CHANGED  {k[0]} {k[1]} {k[2]}: {p0} -> {p1} {u1} ({pct:+.1f}%)")
    if not (added or removed or changed):
        print("no price changes")
        return 0
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv))
