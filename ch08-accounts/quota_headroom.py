#!/usr/bin/env python3
"""Peak tokens-per-minute (TPM) quota needed per account, CompanyASaaSProd extraction.

Chapter 8, Worked example 8.1. Amazon Bedrock throttling reserves input tokens
plus max_tokens up front (Amazon Bedrock User Guide, runtime metrics page,
"EstimatedTPMQuotaUsage", retrieved 2026-12-10), so max_tokens inflates the
quota you consume even when the model writes far fewer tokens.

Status: [TESTED-OFFLINE]. Volumes and peak factors are [ILLUSTRATIVE].
"""
import argparse
import pathlib
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent


def peak_tpm(invoices_per_month, peak_day_factor, busy_hours, input_tokens, max_tokens, retry_rate):
    per_day = invoices_per_month / 30 * peak_day_factor
    per_min = per_day / (busy_hours * 60) * (1 + retry_rate)
    return per_min, per_min * (input_tokens + max_tokens)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-tokens", type=int, default=1500)
    ap.add_argument("--peak-day-factor", type=float, default=3.0, help="month-end day vs average day")
    ap.add_argument("--busy-hours", type=float, default=10.0)
    a = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "common/companyasaasprod_assumptions.yaml"))
    ex = cfg["extraction"]
    retry = 1 - ex["candidates"]["claude-haiku-4-5"]["first_pass"]
    total = 0
    print(f"max_tokens={a.max_tokens} peak_day_factor={a.peak_day_factor} busy_hours={a.busy_hours}")
    for t in cfg["tenants"]:
        rpm, tpm = peak_tpm(t["invoices_per_month"], a.peak_day_factor, a.busy_hours,
                            ex["input_tokens"], a.max_tokens, retry)
        total += tpm
        print(f"  {t['id']:<11} {rpm:7.1f} req/min  {tpm:>11,.0f} reserved TPM")
    print(f"  {'TOTAL':<11} {'':>7}           {total:>11,.0f} reserved TPM")


if __name__ == "__main__":
    main()
