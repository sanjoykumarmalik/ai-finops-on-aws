#!/usr/bin/env python3
"""Return on token spend of each CompanyASaaSProd data-cleaning step. Chapter 17.

Baseline: Claude Haiku 4.5 extraction with the Chapter 14 option C ingestion path
(route + content-hash cache, exact duplicates already removed). Each step is scored by

  net_saving = avoided_downstream_cost - step_cost - quality_cost          (Formula 17.1)
  ROI        = net_saving / step_cost                                     (Formula 17.2)

and evaluated on its own against the baseline (steps S1 and S2 interact; S2's token
saving is net of S1's). Prices [MEASURED] from the Price List snapshots dated 2026-12-10;
shares, timings and quality effects [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].

Usage:  python3 ch17-data-quality/dq_roi.py [--json]
"""
import argparse
import json
import pathlib
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "common"), str(HERE.parent / "ch03-unit-economics"),
                str(HERE.parent / "ch14-ingestion")]
from pricing_lookup import PriceBook  # noqa: E402
from tiered_prices import Tiers  # noqa: E402
import ingestion_cost  # noqa: E402

A = {   # every value [ILLUSTRATIVE]; measure your own with dq_steps.py and query 17-01
    "lambda_gb": 1.0,                       # Arm, the ch14 extraction-prep function
    "normalize": {"tokens_saved": 240, "seconds": 0.02},
    "strip_safe": {"tokens_saved": 1150, "seconds": 0.03, "first_pass_delta": 0.0},
    "strip_naive": {"tokens_saved": 1400, "seconds": 0.02, "first_pass_delta": -0.006},
    "non_invoice": {"share": 0.008, "review_minutes": 1.5,
                    "keyword_catch": 0.75, "keyword_to_classifier": 0.20,   # of non-invoices
                    "invoice_to_classifier": 0.15, "keyword_false_reject": 0.0001,  # of invoices
                    "classifier_recall": 0.95, "classifier_false_reject": 0.0005,
                    "classifier_in_tokens": 1500, "classifier_out_tokens": 5,
                    "false_reject_cost": 15.00, "seconds": 0.01},
    "bad_text_layer": {"share": 0.002, "seconds_per_page": 0.01},
    "layout_tables": {"invoice_share": 0.05, "pages_per_affected_invoice": 0.03 * 2.275 / 0.05,
                      "first_pass_before": 0.80, "first_pass_after": 0.93, "extra_tokens": 250},
    "near_dup": {"share": 0.004, "erp_catch": 0.85, "detect": 0.90, "confirm_minutes": 1.0,
                 "seconds": 0.10},
}


class Econ:
    def __init__(self, cfg, prices, tiers):
        ex, m = cfg["extraction"], cfg["extraction"]["candidates"]["claude-haiku-4-5"]
        hr = cfg["human_review"]
        self.p_in = prices.per_unit_ref(m["price_input"])
        self.p_out = prices.per_unit_ref(m["price_output"])
        nm = cfg["extraction"]["candidates"]["nova-micro"]
        self.micro_in, self.micro_out = prices.per_unit_ref(nm["price_input"]), prices.per_unit_ref(nm["price_output"])
        self.attempt = ex["input_tokens"] * self.p_in + ex["output_tokens"] * self.p_out
        self.retry = (ex["input_tokens"] + ex["retry_extra_input_tokens"]) * self.p_in + ex["output_tokens"] * self.p_out
        self.ff = 1 - m["first_pass"]
        self.retry_pass = m["retry_pass"]
        self.per_min = hr["loaded_cost_per_hour"] / 60
        self.review = hr["minutes_per_invoice"] * self.per_min
        self.rework = cfg["escapes"]["rework_cost_per_escape"]
        self.tiers = tiers
        self.gbs = tiers.unit("AWSLambda", "Lambda-GB-Second-ARM")

    def attempts(self, ff=None):
        return 1 + (self.ff if ff is None else ff)

    def expected(self, ff=None):
        """Model + human cost of one invoice that reaches extraction."""
        ff = self.ff if ff is None else ff
        return self.attempt + ff * self.retry + ff * (1 - self.retry_pass) * self.review

    def failing_doc(self, review_minutes=None):
        """A document that fails validation twice and lands in the review queue."""
        mins = 4.0 if review_minutes is None else review_minutes
        return self.attempt + self.retry + mins * self.per_min

    def lam(self, n, seconds, gb):
        return n * seconds * gb * self.gbs


def steps(cfg, prices, tiers, a=A):
    e = Econ(cfg, prices, tiers)
    n = sum(t["invoices_per_month"] for t in cfg["tenants"])
    pages = sum(t["invoices_per_month"] * t["avg_pages"] for t in cfg["tenants"])
    gb = a["lambda_gb"]
    out = []

    def add(key, name, saving, cost, quality=0.0, note=""):
        net = saving - cost - quality
        out.append({"step": key, "name": name, "avoided": saving, "step_cost": cost, "quality_cost": quality,
                    "net": net, "roi": net / cost if cost else float("inf"), "note": note})

    for key, name in (("normalize", "S1 normalize OCR text"), ("strip_safe", "S2 strip boilerplate, keep terms lines"),
                      ("strip_naive", "S2x strip whole T&C pages (naive)")):
        s = a[key]
        saving = n * e.attempts() * s["tokens_saved"] * e.p_in
        cost = e.lam(n, s["seconds"], gb)
        dff = -s.get("first_pass_delta", 0.0)
        quality = n * (e.expected(e.ff + dff) - e.expected()) if dff else 0.0
        add(key, name, saving, cost, quality)

    s = a["non_invoice"]
    non_inv, inv = n * s["share"], n * (1 - s["share"])
    caught = non_inv * (s["keyword_catch"] + s["keyword_to_classifier"] * s["classifier_recall"])
    to_cls = non_inv * s["keyword_to_classifier"] + inv * s["invoice_to_classifier"]
    false_rej = inv * (s["keyword_false_reject"] + s["invoice_to_classifier"] * s["classifier_false_reject"])
    cls_cost = to_cls * (s["classifier_in_tokens"] * e.micro_in + s["classifier_out_tokens"] * e.micro_out)
    add("non_invoice", "S3 reject non-invoices before extraction",
        caught * e.failing_doc(s["review_minutes"]), cls_cost + e.lam(n, s["seconds"], gb),
        false_rej * (s["false_reject_cost"] - e.expected()),
        note=f"{caught:,.0f} caught, {false_rej:,.0f} invoices wrongly rejected, {to_cls:,.0f} classified by Nova Micro; "
             f"break-even false-reject rate {(caught * e.failing_doc(s['review_minutes']) - cls_cost) / (s['false_reject_cost'] - e.expected()) / inv * 100:.3f}%")
    out[-1]["non_invoices_removed"] = caught

    s = a["bad_text_layer"]
    digital_pages = pages * ingestion_cost.ASSUMPTIONS["born_digital_share"]
    scanned_pages = pages - digital_pages
    affected = n * s["share"]
    ocr = tiers.cost("AmazonTextract", "USE1-AsyncTextPagesProcessed", affected * pages / n, already_used=scanned_pages)
    add("bad_text_layer", "S4 detect broken text layers, OCR instead",
        affected * (e.failing_doc() - e.expected()), e.lam(digital_pages, s["seconds_per_page"], gb) + ocr,
        note=f"{affected:,.0f} invoices; OCR at marginal tier (past 1M pages/month)")

    s = a["layout_tables"]
    affected = n * s["invoice_share"]
    lp = affected * s["pages_per_affected_invoice"]
    layout = tiers.cost("AmazonTextract", "USE1-AsyncLayoutPagesProcessed", lp)
    before = e.expected(1 - s["first_pass_before"])
    after = e.expected(1 - s["first_pass_after"]) + s["extra_tokens"] * e.p_in * e.attempts(1 - s["first_pass_after"])
    add("layout_tables", "S5 Textract Layout for lost-table pages", affected * (before - after), layout,
        note=f"{lp:,.0f} pages at Layout price, text-detection saving not credited")

    s = a["near_dup"]
    nd = n * s["share"]
    caught = nd * s["detect"]
    # Inside the Chapter 3 CPSO: the extraction spend and the duplicate payments that escape
    # (part of the 0.3% escape rate). The ERP duplicate-exception work is outside it; reported only.
    avoided = caught * (e.expected() + (1 - s["erp_catch"]) * e.rework) - caught * s["confirm_minutes"] * e.per_min
    outside = caught * s["erp_catch"] * e.review
    req = n * (tiers.unit("AmazonS3", "Requests-Tier2") + tiers.unit("AmazonS3", "Requests-Tier1"))
    add("near_dup", "S6 MinHash near-duplicate hold", avoided, e.lam(n, s["seconds"], gb) + req,
        note=f"{nd:,.0f} re-scans, {caught:,.0f} held; plus ${outside:,.0f}/month ERP exception work outside CPSO")
    return out, e, n


def failure_budget(cfg, a, e, n):
    """Check that the causes a step removes fit inside the Chapter 3 review queue.
    Returns (reviews by named cause, total reviews implied by first_pass and retry_pass)."""
    total = n * e.ff * (1 - e.retry_pass)
    lt = a["layout_tables"]
    causes = {"non_invoice": n * a["non_invoice"]["share"],
              "bad_text_layer": n * a["bad_text_layer"]["share"],
              "layout_tables": n * lt["invoice_share"] * (1 - lt["first_pass_before"]) * (1 - e.retry_pass)}
    return {"causes": causes, "named": sum(causes.values()), "total_reviews": total}


def summary(cfg, prices, tiers, a=A):
    rows, e, n = steps(cfg, prices, tiers, a)
    costs, inv, _ = ingestion_cost.option_costs(cfg, tiers)
    base = ingestion_cost.cpso_for(cfg, prices, costs["C route_cache"]["per_invoice"],
                                   model_cost_factor=1 - ingestion_cost.ASSUMPTIONS["duplicate_share"])
    adopted = [r for r in rows if r["net"] > 0 and r["step"] != "strip_naive"]
    net = sum(r["net"] for r in adopted)
    monthly_cost = base["total_cost_per_invoice"] * n
    # Formula 17.3. A rejected statement of account is not a successful outcome, but the
    # Chapter 3 model counted it as one (it reached a reviewer and was "resolved"), so the
    # non-invoices the filter removes also leave the denominator.
    hr = cfg["human_review"]["within_sla_share"]
    removed = sum(r.get("non_invoices_removed", 0) for r in adopted)
    successes = base["success_rate"] * n - removed * hr
    return {"failure_budget": failure_budget(cfg, a, e, n), "rows": rows, "baseline_cpso": base["cpso"], "baseline_monthly": monthly_cost,
            "net_monthly_saving": net, "cpso_after": (monthly_cost - net) / successes,
            "adopted": [r["step"] for r in adopted], "haiku_input_per_mtok": e.p_in * 1e6}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = HERE.parent
    cfg = yaml.safe_load(open(root / "common/companyasaasprod_assumptions.yaml"))
    prices, tiers = PriceBook(str(root / cfg["meta"]["pricing_snapshot"])), Tiers()
    s = summary(cfg, prices, tiers)
    if args.json:
        print(json.dumps(s, indent=2, default=str))
        return s
    print(f"Pricing: {prices.stamp}; Textract {tiers.version('AmazonTextract')}; Lambda {tiers.version('AWSLambda')}")
    print(f"Haiku 4.5 input ${s['haiku_input_per_mtok']:.2f}/1M tokens. Shares and quality effects [ILLUSTRATIVE].\n")
    print(f"{'step':<42}{'avoided $':>11}{'step $':>9}{'quality $':>11}{'net $/mo':>11}{'ROI':>9}")
    for r in s["rows"]:
        roi = "inf" if r["roi"] == float("inf") else f"{r['roi']:.0f}x"
        print(f"{r['name']:<42}{r['avoided']:>11,.0f}{r["step_cost"]:>9,.2f}{r['quality_cost']:>11,.0f}"
              f"{r['net']:>11,.0f}{roi:>9}")
    print()
    fb = s["failure_budget"]
    print(f"Review queue: {fb['total_reviews']:,.0f}/month; named causes {fb['named']:,.0f} "
          + ", ".join(f"{k} {v:,.0f}" for k, v in fb["causes"].items()))
    for r in s["rows"]:
        if r["note"]:
            print(f"  {r['step']}: {r['note']}")
    print(f"Baseline CPSO (ch14 option C): ${s['baseline_cpso']:.4f}; monthly ${s['baseline_monthly']:,.0f}")
    print(f"Adopted {', '.join(s['adopted'])}: net ${s['net_monthly_saving']:,.0f}/month; "
          f"CPSO after ${s['cpso_after']:.4f}")
    return s


if __name__ == "__main__":
    main()
