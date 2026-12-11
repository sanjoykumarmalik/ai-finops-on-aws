#!/usr/bin/env python3
"""Lab 54.1: fill the worksheet's measured inputs from Athena (Query 54.1) and write them as a YAML override.
Inputs that AWS does not hold (review and escape rates, labor costs, revenue) stay as you set them.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "ch45-tenant-attribution"))
from statement import athena_rows  # noqa: E402

MAP = {"extraction": ("extraction_model", "extraction_successes"), "assistant": ("assistant_ai", "questions_answered"),
       "agent": ("agent_ai", "exceptions_resolved")}


def to_overrides(rows):
    """rows: [feature, model_cost, successes]. Measured successful invoices replace the worksheet's
    invoices x (1 - escape rate) estimate."""
    out = {}
    for feature, cost, n in rows:
        if feature in MAP:
            cost_key, n_key = MAP[feature]
            out[cost_key] = float(cost)
            out[n_key] = int(n)
    return out


def from_athena(athena, sql, workgroup, path, sleep=None):
    import yaml
    rows = athena_rows(athena, sql, workgroup, **({"sleep": sleep} if sleep else {}))
    ov = to_overrides(rows)
    pathlib.Path(path).write_text(yaml.safe_dump(ov, sort_keys=True))
    return ov
