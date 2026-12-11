#!/usr/bin/env python3
"""Seven-year storage cost of CompanyASaaSProd's AI data under three retention and
lifecycle policies. Chapter 15.

Model: one cohort of objects per dataset per month. Each month, every live
cohort is billed at the rate of the storage class its age puts it in. Transition
requests are billed once per object at the month the cohort moves. Glacier Deep
Archive objects carry 40 KB of overhead each (8 KB at S3 Standard rates, 32 KB at
Deep Archive rates). Objects smaller than 128 KB are not transitioned (S3 default
since September 2024) and stay in their current class.

Prices [MEASURED]: AmazonS3 offer 20261210021106 and AmazonS3GlacierDeepArchive
offer 20261209191954, us-east-1 (common/pricing/batch3-us-east-1-2026-12-10.json).
Volumes, object sizes, access rates [ILLUSTRATIVE]. Status: [TESTED-OFFLINE].
Simplification: S3 Standard is billed at the first-tier rate; CompanyASaaSProd stays under 50 TB.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "common"))
from tiered_prices import Tiers  # noqa: E402

T = Tiers()
RATE = {  # USD per GB-month
    "STANDARD": T.unit("AmazonS3", "TimedStorage-ByteHrs"),
    "STANDARD_IA": T.unit("AmazonS3", "TimedStorage-SIA-ByteHrs"),
    "GLACIER_IR": T.unit("AmazonS3", "TimedStorage-GIR-ByteHrs"),
    "DEEP_ARCHIVE": T.unit("AmazonS3GlacierDeepArchive", "TimedStorage-GDA-ByteHrs"),
    "IT_FREQUENT": T.unit("AmazonS3", "TimedStorage-INT-FA-ByteHrs"),
    "IT_INFREQUENT": T.unit("AmazonS3", "TimedStorage-INT-IA-ByteHrs"),
    "IT_ARCHIVE_INSTANT": T.unit("AmazonS3", "TimedStorage-INT-AIA-ByteHrs"),
}
TRANSITION = {  # USD per object transitioned into the class (lifecycle request)
    "STANDARD_IA": T.unit("AmazonS3", "Requests-SIA-Tier1"),
    "GLACIER_IR": T.unit("AmazonS3", "Requests-GIR-Tier1"),
    "DEEP_ARCHIVE": T.unit("AmazonS3GlacierDeepArchive", "Requests-Tier3"),
}
IT_MONITORING = T.unit("AmazonS3", "Monitoring-Automation-INT")      # per object-month, objects >= 128 KB
GDA_BULK_RETRIEVAL = T.unit("AmazonS3GlacierDeepArchive", "Bulk-Retrieval-Bytes")
GIR_RETRIEVAL = T.unit("AmazonS3", "Retrieval-GIR")
SIA_RETRIEVAL = T.unit("AmazonS3", "Retrieval-SIA")
GDA_OVERHEAD_STD_GB, GDA_OVERHEAD_GDA_GB = 8 / 1024 ** 2, 32 / 1024 ** 2

# CompanyASaaSProd datasets, per month [ILLUSTRATIVE]
DATASETS = {
    #                 objects/month, KB/object, share of a cohort read per month after day 90
    "raw_invoices":   {"objects": 1_200_000, "kb": 250, "read_after_90d": 0.001},
    "ocr_output":     {"objects": 1_200_000, "kb": 60, "read_after_90d": 0.0},
    "invocation_logs_with_bodies": {"objects": 260_000, "kb": 175, "read_after_90d": 0.0},
    "invocation_metadata_parquet": {"objects": 720, "kb": 4_000, "read_after_90d": 0.05},
}
# P4 stores raw invoices older than 30 days as daily per-tenant bundles of about 1,000 invoices
# (one object instead of 1,000). Reading one invoice means restoring its bundle.
BUNDLED = dict(DATASETS, raw_invoices={"objects": 1_200, "kb": 250_000, "read_after_90d": 1 - (1 - 0.001) ** 1000})
COMMON = {
    "ocr_output": {"steps": [(0, "STANDARD")], "expire": 1},
    "invocation_logs_with_bodies": {"steps": [(0, "STANDARD")], "expire": 3},
    "invocation_metadata_parquet": {"steps": [(0, "STANDARD"), (3, "GLACIER_IR")], "expire": 13},
}

# Policies: dataset -> list of (from_age_month, class) and expiry age in months (None = keep)
POLICIES = {
    "P0 keep everything in Standard": {
        d: {"steps": [(0, "STANDARD")], "expire": None} for d in DATASETS},
    "P1 lifecycle schedule": {
        "raw_invoices": {"steps": [(0, "STANDARD"), (1, "STANDARD_IA"), (3, "GLACIER_IR"), (12, "DEEP_ARCHIVE")], "expire": 84},
        "ocr_output": {"steps": [(0, "STANDARD")], "expire": 1},
        "invocation_logs_with_bodies": {"steps": [(0, "STANDARD")], "expire": 3},
        "invocation_metadata_parquet": {"steps": [(0, "STANDARD"), (3, "GLACIER_IR")], "expire": 13},
    },
    "P2 Intelligent-Tiering for raw": {
        "raw_invoices": {"steps": [(0, "IT_FREQUENT"), (1, "IT_INFREQUENT"), (3, "IT_ARCHIVE_INSTANT")], "expire": 84},
        **COMMON},
    "P3 one transition: Glacier IR": {
        "raw_invoices": {"steps": [(0, "STANDARD"), (1, "GLACIER_IR")], "expire": 84},
        **COMMON},
    "P4 bundles to Deep Archive": {
        "raw_invoices": {"steps": [(0, "STANDARD"), (1, "DEEP_ARCHIVE")], "expire": 84},
        **COMMON},
}
DATASETS_FOR = {"P4 bundles to Deep Archive": BUNDLED}


def klass(policy, age):
    c = policy["steps"][0][1]
    for a, k in policy["steps"]:
        if age >= a:
            c = k
    return c


def simulate(policy_set, months=84, datasets=DATASETS):
    """Return list of monthly totals and a dict of cost by component."""
    monthly, parts = [], {"storage": 0.0, "transitions": 0.0, "monitoring": 0.0, "retrieval": 0.0, "gda_overhead": 0.0}
    for m in range(months):
        total = 0.0
        for name, d in datasets.items():
            pol = policy_set[name]
            gb = d["objects"] * d["kb"] / 1024 ** 2
            small = d["kb"] < 128
            for born in range(m + 1):
                age = m - born
                if pol["expire"] is not None and age >= pol["expire"]:
                    continue
                k = "STANDARD" if small and klass(pol, age) in TRANSITION else klass(pol, age)
                c = gb * RATE[k]
                parts["storage"] += c
                if k == "DEEP_ARCHIVE":
                    o = d["objects"] * (GDA_OVERHEAD_STD_GB * RATE["STANDARD"] + GDA_OVERHEAD_GDA_GB * RATE["DEEP_ARCHIVE"])
                    parts["gda_overhead"] += o
                    c += o
                if k.startswith("IT_") and not small:
                    o = d["objects"] * IT_MONITORING
                    parts["monitoring"] += o
                    c += o
                prev = "STANDARD" if age == 0 else klass(pol, age - 1)
                if k != prev and k in TRANSITION and not small:
                    o = d["objects"] * TRANSITION[k]
                    parts["transitions"] += o
                    c += o
                if age >= 3 and d["read_after_90d"]:
                    rgb = gb * d["read_after_90d"]
                    rate = {"DEEP_ARCHIVE": GDA_BULK_RETRIEVAL, "GLACIER_IR": GIR_RETRIEVAL,
                            "STANDARD_IA": SIA_RETRIEVAL}.get(k, 0.0)
                    parts["retrieval"] += rgb * rate
                    c += rgb * rate
                total += c
        monthly.append(total)
    return monthly, parts


def main():
    print("CompanyASaaSProd AI data, 84 months, us-east-1, prices 2026-12-10 [ILLUSTRATIVE volumes]")
    print(f"{'policy':34s}{'month 12':>10s}{'month 84':>10s}{'7-year total':>14s}")
    for name, pol in POLICIES.items():
        monthly, parts = simulate(pol, datasets=DATASETS_FOR.get(name, DATASETS))
        print(f"{name:34s}{monthly[11]:10,.0f}{monthly[83]:10,.0f}{sum(monthly):14,.0f}   "
              + ", ".join(f"{k} {v:,.0f}" for k, v in parts.items() if v))


if __name__ == "__main__":
    main()
