#!/usr/bin/env python3
"""Keep sensitive data out of attribution metadata (Chapter 52).

Attribution metadata travels further than application data: cost allocation tags reach CUR, Cost Explorer,
Budgets and every dashboard built on them (Chapter 49), so finance, account teams and anyone with billing read
access can see them. Bedrock requestMetadata reaches the invocation logs; trace attributes reach X-Ray.
validate() runs in CompanyASaaSProd's gateway on every request before the metadata is attached: allowlisted keys,
a pattern per key, and a deny check for things that look like personal data (an @, a long run of digits).
Values are opaque identifiers; the mapping to names lives in the application database, not in metadata.
Status: [TESTED-OFFLINE].
"""
import re

SCHEMA = {
    "tenant_id": re.compile(r"^t-[a-z0-9-]{2,32}$"),
    "feature": re.compile(r"^(extraction|assistant|agent|evaluation|platform-[a-z-]+)$"),
    "plan": re.compile(r"^(enterprise|growth|starter)$"),
    "trace_id": re.compile(r"^1-[0-9a-z-]{8,48}$"),
    "decision_id": re.compile(r"^D-\d{4}-\d{3}$"),
}
MAX_LEN = 64
DIGIT_RUN = re.compile(r"\d{9,}")


def validate(metadata):
    """Returns a list of problems; an empty list means the metadata may be attached."""
    problems = []
    for k, v in metadata.items():
        if k not in SCHEMA:
            problems.append(f"key not allowed: {k}")
            continue
        v = str(v)
        if "@" in v or (k != "trace_id" and DIGIT_RUN.search(v)):
            problems.append(f"{k}: looks like personal or account data")
        elif len(v) > MAX_LEN or not SCHEMA[k].match(v):
            problems.append(f"{k}: value does not match its pattern")
    return problems
