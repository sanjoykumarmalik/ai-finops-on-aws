#!/usr/bin/env python3
"""Lab 36.1: ask Cost Explorer for a Savings Plans recommendation and compare it with Formula 36.1.
Cost Explorer looks back 7, 30 or 60 days, so run it only after the look-back window contains no usage from
before right-sizing (Chapters 34 and 35). The recommendation is advice; the purchase is a separate,
irreversible step this script never takes.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import argparse

import boto3

TYPES = {"compute": "COMPUTE_SP", "ec2-instance": "EC2_INSTANCE_SP", "sagemaker": "SAGEMAKER_SP"}


def recommend(ce, sp_type, term="THREE_YEARS", payment="NO_UPFRONT", lookback="THIRTY_DAYS"):
    r = ce.get_savings_plans_purchase_recommendation(SavingsPlansType=TYPES[sp_type], TermInYears=term,
                                                     PaymentOption=payment, LookbackPeriodInDays=lookback)
    rec = r.get("SavingsPlansPurchaseRecommendation", {})
    s = rec.get("SavingsPlansPurchaseRecommendationSummary", {})
    return {"type": sp_type, "term": term, "lookback": lookback,
            "hourly_commitment": float(s.get("HourlyCommitmentToPurchase", 0) or 0),
            "estimated_monthly_savings": float(s.get("EstimatedMonthlySavingsAmount", 0) or 0),
            "estimated_savings_pct": float(s.get("EstimatedSavingsPercentage", 0) or 0),
            "current_on_demand_spend": float(s.get("CurrentOnDemandSpend", 0) or 0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--type", choices=TYPES, default="compute")
    ap.add_argument("--term", default="THREE_YEARS", choices=["ONE_YEAR", "THREE_YEARS"])
    ap.add_argument("--formula-commit", type=float, default=0.5609, help="commit $/h from commitments.py")
    a = ap.parse_args()
    r = recommend(boto3.client("ce", region_name="us-east-1"), a.type, a.term)
    print(f"Cost Explorer {r['type']} {r['term']}: commit ${r['hourly_commitment']:.4f}/h, saves "
          f"${r['estimated_monthly_savings']:,.0f}/month ({r['estimated_savings_pct']:.1f}% of on-demand spend in scope)")
    gap = r["hourly_commitment"] - a.formula_commit
    print(f"Formula 36.1: ${a.formula_commit:.4f}/h; difference ${gap:+.4f}/h. "
          "A larger recommendation usually means pre-right-sizing usage in the look-back, or other compute in scope.")


if __name__ == "__main__":
    main()
