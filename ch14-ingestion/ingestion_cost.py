#!/usr/bin/env python3
"""Document-processing cost per invoice and per successful outcome for
CompanyASaaSProd's ingestion options. Chapter 14.

Replaces the Chapter 3 placeholder `non_model_costs_per_invoice.document_processing`
(USD 0.010 per invoice) with verified Price List rates.

Options (all per month, us-east-1, Price List 2026-12-10):
  A  ocr_all        Textract DetectDocumentText on every page (async API for multipage PDFs)
  B  route          Born-digital PDFs: text layer read on AWS Lambda (Arm); OCR only scanned pages
  C  route_cache    B plus a content-hash cache that skips duplicate submissions entirely
  D  bda_custom     Bedrock Data Automation custom output (blueprint) replaces OCR + LLM extraction
  E  claude_pdf     No OCR: the PDF goes to Claude Haiku 4.5 as a document block with visual
                    understanding (adds up to 1,568 image tokens per page)

Prices [MEASURED]: common/pricing/batch3-us-east-1-2026-12-10.json and the Chapter 6 snapshot.
Volumes, shares, timings and quality effects [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import argparse
import copy
import json
import pathlib
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "common"), str(HERE.parent / "ch03-unit-economics")]
from pricing_lookup import PriceBook  # noqa: E402
from tiered_prices import Tiers  # noqa: E402
import cpso_calculator  # noqa: E402

ASSUMPTIONS = {
    "born_digital_share": 0.45,        # pages with a usable text layer (measure with page_router.py)
    "duplicate_share": 0.025,          # submissions that are byte-identical re-sends
    "lambda_gb": 1.0,                  # Lambda memory for text-layer extraction, Arm
    "lambda_seconds_per_page": 0.30,
    "image_tokens_per_page": 1568,     # Claude PDF support: at most 1,568 visual tokens per page
    "bda_pages_per_invoice_extra_fields": 0,
}


def pages(cfg):
    return {t["id"]: t["invoices_per_month"] * t["avg_pages"] for t in cfg["tenants"]}


def option_costs(cfg, tiers, a=ASSUMPTIONS):
    inv = sum(t["invoices_per_month"] for t in cfg["tenants"])
    pg = sum(pages(cfg).values())
    ocr = lambda n: tiers.cost("AmazonTextract", "USE1-AsyncTextPagesProcessed", n)  # noqa: E731
    lam_gbs = lambda n: n * a["lambda_gb"] * a["lambda_seconds_per_page"]  # noqa: E731
    lam = lambda n: (tiers.cost("AWSLambda", "Lambda-GB-Second-ARM", lam_gbs(n))  # noqa: E731
                     + n * tiers.unit("AWSLambda", "Request"))
    digital, scanned = pg * a["born_digital_share"], pg * (1 - a["born_digital_share"])
    uniq = 1 - a["duplicate_share"]
    out = {
        "A ocr_all": ocr(pg),
        "B route": ocr(scanned) + lam(digital),
        "C route_cache": ocr(scanned * uniq) + lam(digital * uniq) + lam(inv),  # hash every submission
        "D bda_custom": tiers.cost("AmazonBedrock", "USE1-DataAutomation-Custom-PagesProcessed", pg),
        "E claude_pdf": 0.0,
    }
    return {k: {"monthly": v, "per_invoice": v / inv} for k, v in out.items()}, inv, pg


def cpso_for(cfg, prices, doc_cost_per_invoice, extra_input_tokens=0, model_cost_factor=1.0, model="claude-haiku-4-5"):
    c = copy.deepcopy(cfg)
    c["non_model_costs_per_invoice"]["document_processing"] = doc_cost_per_invoice
    c["extraction"]["input_tokens"] += extra_input_tokens
    r = cpso_calculator.evaluate(c, model, prices)
    if model_cost_factor != 1.0:   # duplicates skip the model call too
        r["total_cost_per_invoice"] -= r["model_cost"] * (1 - model_cost_factor)
        r["model_cost"] *= model_cost_factor
        r["cpso"] = r["total_cost_per_invoice"] / r["success_rate"]
    return r


def report(cfg, prices, tiers, a=ASSUMPTIONS):
    costs, inv, pg = option_costs(cfg, tiers, a)
    rows = []
    base = cpso_for(cfg, prices, costs["A ocr_all"]["per_invoice"])
    for k, v in costs.items():
        if k == "C route_cache":
            r = cpso_for(cfg, prices, v["per_invoice"], model_cost_factor=1 - a["duplicate_share"])
        elif k == "E claude_pdf":
            r = cpso_for(cfg, prices, 0.0, extra_input_tokens=round(a["image_tokens_per_page"] * pg / inv))
        elif k == "D bda_custom":
            # Same quality as Haiku assumed; LLM extraction removed
            r = cpso_for(cfg, prices, v["per_invoice"])
            r["total_cost_per_invoice"] -= r["model_cost"]
            r["model_cost"] = 0.0
            r["cpso"] = r["total_cost_per_invoice"] / r["success_rate"]
        else:
            r = cpso_for(cfg, prices, v["per_invoice"])
        rows.append({"option": k, "doc_monthly": v["monthly"], "doc_per_invoice": v["per_invoice"],
                     "model_cost": r["model_cost"], "cpso": r["cpso"], "cpso_delta_vs_A": r["cpso"] - base["cpso"]})
    review_cost = cfg["human_review"]["minutes_per_invoice"] / 60 * cfg["human_review"]["loaded_cost_per_hour"]
    bda = next(x for x in rows if x["option"].startswith("D"))
    breakeven_pp = bda["cpso_delta_vs_A"] * base["success_rate"] / review_cost * 100
    return rows, inv, pg, base, breakeven_pp


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    cfg = yaml.safe_load(open(HERE.parent / "common/companyasaasprod_assumptions.yaml"))
    prices = PriceBook(cfg["meta"]["pricing_snapshot"])
    rows, inv, pg, base, be = report(cfg, prices, Tiers())
    if args.json:
        print(json.dumps(rows, indent=1))
        return
    print(f"CompanyASaaSProd ingestion, one month: {inv:,.0f} invoices, {pg:,.0f} pages "
          f"({pg / inv:.3f} pages/invoice). us-east-1, prices 2026-12-10.")
    print(f"{'option':16s}{'doc USD/month':>15s}{'doc USD/inv':>13s}{'model USD/inv':>15s}{'CPSO':>9s}{'vs A':>10s}")
    for r in rows:
        print(f"{r['option']:16s}{r['doc_monthly']:15,.0f}{r['doc_per_invoice']:13.5f}{r['model_cost']:15.5f}"
              f"{r['cpso']:9.4f}{r['cpso_delta_vs_A']:+10.4f}")
    print(f"Chapter 3 placeholder was USD 0.01000 per invoice; option A measures "
          f"{rows[0]['doc_per_invoice']:.5f}.")
    print(f"D breaks even with A only if it cuts the human-review rate by {be:.2f} percentage points "
          f"(Haiku's rate is {base['human_review_rate'] * 100:.2f}%).")


if __name__ == "__main__":
    main()
