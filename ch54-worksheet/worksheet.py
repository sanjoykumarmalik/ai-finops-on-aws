#!/usr/bin/env python3
"""The unit-economics worksheet, filled in for CompanyASaaSProd (Chapter 54).

One row per feature, Formula 1.1 / 3.5 in full:
  CPSO = (model + other AI + platform share + reviews + rework + human exception handling) / successful outcomes
then the business view: revenue (Chapter 50 prices), gross margin, and the CPSO path each feature took through the
book. Every input names its chapter and its label. Override inputs with a YAML file to fill in your own:
  python3 ch54-worksheet/worksheet.py --inputs my_inputs.yaml --xlsx my_worksheet.xlsx
build_xlsx() writes the same worksheet as a spreadsheet whose cells are live formulas over an Inputs sheet.
Status: [TESTED-OFFLINE] (the spreadsheet is recalculated with LibreOffice in the test when it is installed).
"""
import argparse
import csv
import pathlib

HERE = pathlib.Path(__file__).resolve().parent

# key: (value, unit, label, source)
INPUTS = {
    "invoices": (1_200_000, "invoices/month", "ILLUSTRATIVE", "Ch 4"),
    "escape_rate": (0.0017, "share", "ILLUSTRATIVE", "Ch 25, policy D"),
    "review_rate": (0.0049, "share", "ILLUSTRATIVE", "Ch 25, policy D"),
    "review_usd": (3.00, "USD/review", "ILLUSTRATIVE", "Ch 3 (4 min x USD 45/h)"),
    "rework_usd": (30.00, "USD/escape", "ILLUSTRATIVE", "Ch 3"),
    "extraction_model": (22_624.0, "USD/month", "MEASURED prices", "Ch 45 + Ch 25 policy D delta"),
    "ocr": (2_538.0, "USD/month", "MEASURED prices", "Ch 14"),
    "gl_classifier": (156.0, "USD/month", "MEASURED prices", "Ch 31"),
    "questions_answered": (154_800, "answers/month", "ILLUSTRATIVE", "Ch 38"),
    "assistant_ai": (330.0, "USD/month", "MEASURED prices", "Ch 40"),
    "exceptions_resolved": (54_000, "exceptions/month", "ILLUSTRATIVE", "Ch 41"),
    "agent_ai": (1_627.0, "USD/month", "MEASURED prices", "Ch 42"),
    "agent_human": (216_123.0, "USD/month", "ILLUSTRATIVE", "Ch 41, Ch 50 tenant factors"),
    "platform_extraction": (629.0, "USD/month", "MEASURED prices", "Ch 44 activity allocation"),
    "platform_assistant": (412.0, "USD/month", "MEASURED prices", "Ch 44"),
    "platform_agent": (398.0, "USD/month", "MEASURED prices", "Ch 44"),
    "revenue": (1_187_500.0, "USD/month", "ILLUSTRATIVE", "Ch 50 plan prices"),
}
# CPSO path through the book, USD per success (extraction, agent) or per 1K answers (assistant)
PATH = {
    "extraction": [("Ch 3 baseline (Haiku 4.5)", 0.1737), ("Ch 17 data quality", 0.1369), ("Ch 25 routing D", 0.0903)],
    "assistant (per 1K answers)": [("Ch 38 baseline", 6.98), ("Ch 39 S3 Vectors", 4.73), ("Ch 40 retrieval", 2.13)],
    "agent": [("Ch 41 agent for all", 4.53), ("Ch 41 workflow-then-agent", 4.04)],
}


def values(inputs=None):
    v = {k: x[0] for k, x in INPUTS.items()}
    v.update(inputs or {})
    return v


def compute(inputs=None):
    v = values(inputs)
    inv = v["invoices"]
    ext = {"model": v["extraction_model"], "other AI": v["ocr"] + v["gl_classifier"],
           "platform": v["platform_extraction"], "reviews": inv * v["review_rate"] * v["review_usd"],
           "rework": inv * v["escape_rate"] * v["rework_usd"], "human exceptions": 0.0,
           "successes": v.get("extraction_successes") or inv * (1 - v["escape_rate"])}
    asst = {"model": v["assistant_ai"], "other AI": 0.0, "platform": v["platform_assistant"], "reviews": 0.0,
            "rework": 0.0, "human exceptions": 0.0, "successes": v["questions_answered"]}
    agent = {"model": v["agent_ai"], "other AI": 0.0, "platform": v["platform_agent"], "reviews": 0.0,
             "rework": 0.0, "human exceptions": v["agent_human"], "successes": v["exceptions_resolved"]}
    rows = {"extraction": ext, "assistant": asst, "agent": agent}
    for r in rows.values():
        r["total"] = sum(r[k] for k in ("model", "other AI", "platform", "reviews", "rework", "human exceptions"))
        r["CPSO"] = r["total"] / r["successes"]
        r["AI share"] = (r["model"] + r["other AI"] + r["platform"]) / r["total"]
    total = sum(r["total"] for r in rows.values())
    return rows, {"COGS": total, "revenue": v["revenue"], "gross margin": 1 - total / v["revenue"],
                  "AI share of COGS": sum(r["model"] + r["other AI"] + r["platform"] for r in rows.values()) / total}


COLS = ("model", "other AI", "platform", "reviews", "rework", "human exceptions", "total", "successes", "CPSO")


def build_xlsx(path, inputs=None):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    v = values(inputs)
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    ws.append(["input", "value", "unit", "label", "source"])
    ref = {}
    for i, (k, (val, unit, label, src)) in enumerate(INPUTS.items(), start=2):
        ws.append([k, v[k], unit, label, src])
        ref[k] = f"Inputs!$B${i}"
    w = wb.create_sheet("Worksheet")
    w.append(["feature"] + list(COLS))
    f = {
        "extraction": [ref["extraction_model"], f"{ref['ocr']}+{ref['gl_classifier']}", ref["platform_extraction"],
                       f"{ref['invoices']}*{ref['review_rate']}*{ref['review_usd']}",
                       f"{ref['invoices']}*{ref['escape_rate']}*{ref['rework_usd']}", "0", None,
                       str(v["extraction_successes"]) if v.get("extraction_successes")
                       else f"{ref['invoices']}*(1-{ref['escape_rate']})"],
        "assistant": [ref["assistant_ai"], "0", ref["platform_assistant"], "0", "0", "0", None,
                      ref["questions_answered"]],
        "agent": [ref["agent_ai"], "0", ref["platform_agent"], "0", "0", ref["agent_human"], None,
                  ref["exceptions_resolved"]],
    }
    for r, (feat, cells) in enumerate(f.items(), start=2):
        row = [feat] + [f"={c}" for c in cells[:6]] + [f"=SUM(B{r}:G{r})", f"={cells[7]}", f"=H{r}/I{r}"]
        w.append(row)
    w.append(["total", "", "", "", "", "", "", "=SUM(H2:H4)"])
    w.append(["revenue", "", "", "", "", "", "", f"={ref['revenue']}"])
    w.append(["gross margin", "", "", "", "", "", "", "=1-H5/H6"])
    for c in w[1]:
        c.font = Font(bold=True)
    p = wb.create_sheet("CPSO path")
    p.append(["feature", "step", "CPSO"])
    for feat, steps in PATH.items():
        for step, val in steps:
            p.append([feat, step, val])
    idx = wb.create_sheet("Formulas")
    with open(HERE / "formulas.csv") as fh:
        for row in csv.reader(fh):
            idx.append(row)
    wb.save(path)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", help="YAML file of input overrides")
    ap.add_argument("--xlsx", help="write the spreadsheet here")
    a = ap.parse_args()
    ov = None
    if a.inputs:
        import yaml
        ov = yaml.safe_load(open(a.inputs))
    rows, summary = compute(ov)
    print("CompanyASaaSProd unit-economics worksheet, November, USD per month [labels per input in INPUTS]")
    print(f"  {'feature':11s}" + "".join(f"{c:>17s}" for c in COLS))
    for feat, r in rows.items():
        print(f"  {feat:11s}" + "".join(f"{r[c]:17,.4f}" if c == "CPSO" else f"{r[c]:17,.0f}" for c in COLS))
    print(f"\n  COGS USD {summary['COGS']:,.0f}; revenue USD {summary['revenue']:,.0f}; gross margin "
          f"{summary['gross margin']:.1%}; AI (model + other AI + platform) {summary['AI share of COGS']:.1%} of COGS")
    print("\nCPSO path through the book:")
    for feat, steps in PATH.items():
        print(f"  {feat:28s} " + " -> ".join(f"{s} {v:g}" for s, v in steps))
    if a.xlsx:
        print("\nwrote", build_xlsx(a.xlsx, ov))


if __name__ == "__main__":
    main()
