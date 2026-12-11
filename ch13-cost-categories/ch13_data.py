"""Offline data for Chapter 13: simulated EKS split cost allocation rows and a
cost category rule evaluator, added to the common synthetic CompanyASaaSProd CUR.

Everything here is [SIMULATED]. Column names follow the CUR 2.0 table
dictionary (split_line_item_*, cost_category). The usage-type strings and
pod resource IDs on split rows are illustrative; check yours with Query 13.1's
first statement before relying on string matches.

The rule evaluator implements the subset of the Cost Categories expression
language used in cost-categories.yaml (Dimensions SERVICE_CODE and
LINKED_ACCOUNT, Tags, And, Or, INHERITED_VALUE from TAG), evaluated top-down
with first match winning. It exists to test the rules against data offline;
AWS's own evaluation is authoritative.
"""
import datetime as dt
import json
import pathlib

import yaml

import split_cost_model as scm

HERE = pathlib.Path(__file__).resolve().parent
AI_ACCOUNT = "222233334444"
NODE_ID = "i-0ab12cd34ef567890"
CLUSTER = "companyasaasprod-ml"


def add_columns(con):
    for col, typ in (("split_line_item_parent_resource_id", "VARCHAR"), ("split_line_item_split_cost", "DOUBLE"),
                     ("split_line_item_unused_cost", "DOUBLE"), ("split_line_item_split_usage", "DOUBLE"),
                     ("cost_category", "MAP(VARCHAR, VARCHAR)")):
        con.execute(f"ALTER TABLE cur ADD COLUMN IF NOT EXISTS {col} {typ}")


def insert_eks_rows(con, period="2026-11", eval_hours_per_day=6, scale=1.0):
    """One g6.12xlarge node all month; split rows per pod, resource and day.
    scale multiplies costs and usage, to match the scale of the common synthetic data."""
    year, month = map(int, period.split("-"))
    days = [dt.date(year, month, d) for d in range(1, 31)]
    phases = ((eval_hours_per_day, scm.companyasaasprod_node(True)), (24 - eval_hours_per_day, scm.companyasaasprod_node(False)))
    base = ("billing_period, bill_payer_account_id, line_item_usage_account_id, line_item_usage_account_name, "
            "line_item_line_item_type, line_item_usage_start_date, line_item_product_code, product_servicecode, "
            "product_product_family, product_region_code, line_item_usage_type, line_item_operation, "
            "line_item_resource_id, line_item_usage_amount, pricing_unit, line_item_unblended_cost, "
            "pricing_public_on_demand_cost, tags, split_line_item_parent_resource_id, split_line_item_split_cost, "
            "split_line_item_unused_cost, split_line_item_split_usage")
    sql = f"INSERT INTO cur ({base}) VALUES ({','.join('?' * 22)})"
    rows = []
    for day in days:
        ts = dt.datetime(day.year, day.month, day.day)
        # The parent instance line item carries the instance cost
        cost = 24 * 4.6016 * scale
        rows.append([period, "111122223333", AI_ACCOUNT, "companyasaasprod-prod-ai", "Usage", ts, "AmazonEC2", "AmazonEC2",
                     "Compute Instance", "us-east-1", "BoxUsage:g6.12xlarge", "RunInstances", NODE_ID, 24 * scale, "Hrs",
                     cost, cost, {"accountTag/env": "prod", "resourceTags/aws:eks:cluster-name": CLUSTER,
                                  "resourceTags/cost-pool": "direct-compute"}, None, None, None, None])
        acc = {}
        for hours, node in phases:
            pods, _, _ = scm.split(node)
            alloc = {p.name: p.allocated(scm.default_mode(node)) for p in node.pods}
            for r in pods:
                for res, ut in (("gpu", "EKS-EC2-GPU-Hours"), ("vcpu", "EKS-EC2-vCPU-Hours"), ("memory", "EKS-EC2-GB-Hours")):
                    k = (r["pod"], r["namespace"], res, ut)
                    a = acc.setdefault(k, [0.0, 0.0, 0.0])
                    a[0] += hours * r[f"{res}_split_cost"]
                    a[1] += hours * r[f"{res}_unused_cost"]
                    a[2] += hours * alloc[r["pod"]][res]
        for (pod, ns, res, ut), (split_c, unused_c, usage) in acc.items():
            if split_c == 0 and unused_c == 0:
                continue
            rows.append([period, "111122223333", AI_ACCOUNT, "companyasaasprod-prod-ai", "Usage", ts, "AmazonEC2",
                         "AmazonEC2", "Compute Instance", "us-east-1", f"USE1-{ut}", "EKSPod-EC2",
                         f"arn:aws:eks:us-east-1:{AI_ACCOUNT}:pod/{CLUSTER}/{ns}/{pod}/sim-uid",
                         usage * scale, "Hrs", 0.0, 0.0,
                         {"accountTag/env": "prod", "resourceTags/aws:eks:cluster-name": CLUSTER,
                          "resourceTags/aws:eks:namespace": ns, "resourceTags/aws:eks:node": NODE_ID},
                         NODE_ID, split_c * scale, unused_c * scale, usage * scale])
    con.executemany(sql, rows)
    return len(rows)


# ---- cost category evaluator -------------------------------------------------

class _Loader(yaml.SafeLoader):
    pass


def _intrinsic(loader, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    return loader.construct_sequence(node) if isinstance(node, yaml.SequenceNode) else loader.construct_mapping(node)


for _t in ("!Sub", "!Ref", "!GetAtt", "!Join"):
    _Loader.add_constructor(_t, _intrinsic)


def load_categories(path=HERE / "cost-categories.yaml", params=None):
    params = params or {"AppAccountId": "111122223333"}
    tpl = yaml.load(path.read_text(), Loader=_Loader)
    cats = {}
    for res in tpl["Resources"].values():
        if res["Type"] != "AWS::CE::CostCategory":
            continue
        p = res["Properties"]
        rules = p["Rules"]
        for k, v in params.items():
            rules = rules.replace("${" + k + "}", v)
        cats[p["Name"]] = {"rules": json.loads(rules), "default": p.get("DefaultValue"),
                           "split": json.loads(p.get("SplitChargeRules", "[]"))}
    return cats


def _match(expr, row):
    if "Or" in expr:
        return any(_match(e, row) for e in expr["Or"])
    if "And" in expr:
        return all(_match(e, row) for e in expr["And"])
    if "Not" in expr:
        return not _match(expr["Not"], row)
    if "Dimensions" in expr:
        d = expr["Dimensions"]
        field = {"SERVICE_CODE": "line_item_product_code", "LINKED_ACCOUNT": "line_item_usage_account_id"}[d["Key"]]
        return row.get(field) in d["Values"]
    if "Tags" in expr:
        t = expr["Tags"]
        return (row.get("tags") or {}).get(f"resourceTags/{t['Key']}") in t["Values"]
    raise ValueError(f"unsupported expression {expr}")


def categorize(cat, row):
    for rule in cat["rules"]:
        if rule.get("Type") == "INHERITED_VALUE":
            iv = rule["InheritedValue"]
            v = (row.get("tags") or {}).get(f"resourceTags/{iv['DimensionKey']}")
            if v:
                return v
            continue
        if _match(rule["Rule"], row):
            return rule["Value"]
    return cat["default"]


def apply_cost_categories(con, cats=None):
    cats = cats or load_categories()
    df = con.execute("SELECT rowid AS rid, line_item_product_code, line_item_usage_account_id, tags FROM cur").fetchdf()
    import pandas as pd
    out = pd.DataFrame({"rid": df.rid, "cc": [
        {name: categorize(c, {"line_item_product_code": r.line_item_product_code,
                              "line_item_usage_account_id": r.line_item_usage_account_id,
                              "tags": dict(r.tags) if r.tags is not None else {}})
         for name, c in cats.items()} for r in df.itertuples()]})
    out["keys"] = out.cc.apply(lambda m: list(m.keys()))
    out["vals"] = out.cc.apply(lambda m: list(m.values()))
    con.register("cc_df", out[["rid", "keys", "vals"]])
    con.execute("UPDATE cur SET cost_category = MAP(cc_df.keys, cc_df.vals) FROM cc_df WHERE cur.rowid = cc_df.rid")
    con.unregister("cc_df")
    return cats
