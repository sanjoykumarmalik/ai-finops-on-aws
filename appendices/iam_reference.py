"""Appendix A: read every lab's IAM policy and check it against the Service Authorization Reference snapshot.

Status: [TESTED-OFFLINE] (test_appendices.py).
"""
import glob
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SNAPSHOT = pathlib.Path(__file__).with_name("service-reference-2026-12-10.json")


# Actions granted on Resource "*" although the reference lists a resource type, and why (Appendix A, Table A.2).
KEPT_WILDCARD = {
    "ce:GetCostAndUsage": "billingview is optional; without BillingViewArn the call reads the account's own billing view",
    "ce:GetDimensionValues": "billingview is optional, as for GetCostAndUsage",
    "ce:GetCostForecast": "billingview is optional, as for GetCostAndUsage",
    "ce:GetAnomalyMonitors": "list call used to discover every monitor in the account",
    "cloudwatch:GetMetricData": "the labs read AWS-published metrics by namespace and dimension; dataset does not cover them",
    "cloudwatch:ListMetrics": "as for GetMetricData",
    "bcm-data-exports:GetTable": "the CUR 2.0 table is an AWS-owned resource, not one in the lab account",
    "bcm-data-exports:CreateExport": "the export ARN does not exist before creation",
    "savingsplans:DescribeSavingsPlans": "list call used to read every plan in the account",
}


def as_list(v):
    return [v] if isinstance(v, str) else list(v or [])


def policies():
    """Yield (chapter, file, statement) for every iam-policy*.json in the repository."""
    for p in sorted(glob.glob(str(ROOT / "ch*" / "iam-policy*.json"))):
        path = pathlib.Path(p)
        chapter = int(path.parent.name[2:4])
        for st in json.loads(path.read_text())["Statement"]:
            yield chapter, path.relative_to(ROOT).as_posix(), st


def all_actions():
    return sorted({a for _, _, st in policies() for a in as_list(st.get("Action")) + as_list(st.get("NotAction"))})


def lab_name(file):
    m = re.search(r"iam-policy-lab-(\d+)-(\d+)(?:-([\w-]+))?\.json$", file)
    if not m:
        return pathlib.Path(file).stem
    return f"Lab {m.group(1)}.{m.group(2)}" + (f" ({m.group(3)})" if m.group(3) else "")


def short(resource):
    return re.sub(r"arn:aws:([\w-]+):[\w-]*:[\w*]*:", r"\1:", resource)


def load_snapshot():
    return json.loads(SNAPSHOT.read_text())["services"]


def check(snapshot=None):
    """Return findings: unknown actions, and Allow statements on Resource "*" for actions that can be scoped.

    A wildcard action (s3:Get*) is matched against the snapshot by prefix.
    """
    snapshot = snapshot or load_snapshot()
    findings = []
    for chapter, file, st in policies():
        resources = as_list(st.get("Resource"))
        for action in as_list(st.get("Action")) + as_list(st.get("NotAction")):
            svc, name = action.split(":", 1)
            names = snapshot.get(svc, {})
            if name.endswith("*"):
                matched = [n for n in names if n.startswith(name[:-1])]
            else:
                matched = [n for n in names if n.lower() == name.lower()]
            if not matched:
                findings.append((file, action, "action not in the Service Authorization Reference"))
                continue
            if st["Effect"] == "Allow" and resources == ["*"] and "Condition" not in st:
                scoped = [n for n in matched if names[n]["resources"]]
                if scoped and not name.endswith("*") and action not in KEPT_WILDCARD:
                    findings.append((file, action, "Resource * but the action supports: "
                                     + ", ".join(names[scoped[0]]["resources"])))
    return findings


def rows():
    """One row per statement for Appendix A."""
    out = []
    for chapter, file, st in policies():
        acts = as_list(st.get("Action")) or ["NOT " + a for a in as_list(st.get("NotAction"))]
        res = as_list(st.get("Resource")) or ["NOT " + r for r in as_list(st.get("NotResource"))]
        out.append({"chapter": chapter, "lab": lab_name(file), "file": file, "sid": st.get("Sid", ""),
                    "effect": st["Effect"], "actions": acts, "resources": [short(r) for r in res],
                    "condition": ", ".join(sorted({k for op in st.get("Condition", {}).values() for k in op}))})
    return out
