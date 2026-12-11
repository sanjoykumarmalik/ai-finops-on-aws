#!/usr/bin/env python3
"""Snapshot the AWS Service Authorization Reference (machine-readable) for every service the labs' policies use.

Writes service-reference-2026-12-10.json: {service: {action: [resource types it can be scoped to]}}, plus
condition keys per action. Source: https://servicereference.us-east-1.amazonaws.com/ (retrieved 2026-12-10).
Run from the repository root:  python3 appendices/snapshot_service_reference.py
Status: run once with network access on 2026-12-10; Appendix A and test_appendices.py read the snapshot offline.
"""
import json
import pathlib
import urllib.request

import iam_reference

INDEX = "https://servicereference.us-east-1.amazonaws.com/"
OUT = pathlib.Path(__file__).with_name("service-reference-2026-12-10.json")


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def main():
    urls = {s["service"]: s["url"] for s in fetch(INDEX)}
    needed = sorted({a.split(":")[0] for a in iam_reference.all_actions()})
    snap = {"retrieved": "2026-12-10", "source": INDEX, "services": {}}
    for svc in needed:
        doc = fetch(urls[svc])
        snap["services"][svc] = {
            a["Name"]: {"resources": [r["Name"] for r in a.get("Resources", [])],
                        "conditions": a.get("ActionConditionKeys", [])}
            for a in doc.get("Actions", [])}
    OUT.write_text(json.dumps(snap, indent=1, sort_keys=True))
    print(f"wrote {OUT.name}: {len(needed)} services")


if __name__ == "__main__":
    main()
