#!/usr/bin/env python3
"""Which security controls are non-negotiable, and how are they funded? Chapter 52.

Formula 52.1 (classify a control):
  required    a law, a contract or the audit scope requires it            -> non-negotiable, in COGS for everyone
  justified   annual cost < annual expected loss it avoids (p x impact)  -> fund it, in COGS for everyone
  tenant ask  one tenant's contract requires it                           -> Formula 50.2: price it if its floor
                                                                             is material, absorb it otherwise
  otherwise   do not buy it; prevent the risk another way if one exists
Costs are computed from the `batch7` Price List snapshot (KMS, CloudTrail, CloudWatch, Comprehend) or carried from
the chapter that decided them (Chapters 29, 30, 31, 44). Volumes and risk numbers are [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))
from tiered_prices import BATCH7, Tiers  # noqa: E402
from companyasaasprod_platform import OUTCOMES  # noqa: E402

T = Tiers(BATCH7)
P = {"key": T.unit("awskms", "us-east-1-KMS-Keys"), "kms_req": T.unit("awskms", "us-east-1-KMS-Requests"),
     "data_event": T.unit("AWSCloudTrail", "USE1-DataEventsRecorded"),
     "ingest": T.unit("AmazonCloudWatch", "USE1-DataProcessing-Bytes"),
     "store": T.unit("AmazonCloudWatch", "USE1-TimedStorage-ByteHrs")}

TENANT_COUNT = 415                       # Chapter 32
DATA_CLASSES = 4                         # invoices, extracted fields, conversation text, logs
ROTATED_KEY = 3                          # key versions billed once a key has rotated twice (pricing page)
S3_OPS_PER_INVOICE = 4                   # put source, Textract read, put fields, application read
BUCKET_KEY_REDUCTION = 0.99              # S3 Bucket Keys: "up to 99%" fewer KMS requests (S3 User Guide)
REQUESTS = sum(OUTCOMES.values())        # requests carrying attribution metadata, about 1.41 million a month
PII_UNITS_MIN = 3                        # Comprehend bills at least 3 units (300 characters) per request
EXTRACTION_TEXT_GB = 36.0                # full prompt+response text for 1.2M invoices, about 30 KB each
ASSISTANT_TEXT_GB = 1.2


def kms(keys, encrypted_ops, bucket_keys=True):
    req = encrypted_ops * (1 - BUCKET_KEY_REDUCTION if bucket_keys else 1)
    return keys * ROTATED_KEY * P["key"] + req * P["kms_req"]


def log_text(gb_month, months):
    """CloudWatch Logs for full text: ingestion plus the steady-state stored volume."""
    return gb_month * P["ingest"] + gb_month * months * P["store"]


def comprehend(api, requests):
    units = requests * PII_UNITS_MIN
    return T.cost("comprehend", f"USE1-{api}", units)


CONTROLS = {
    # name: (USD per month, class reason, annual expected loss avoided or None)
    "KMS key per data class, S3 Bucket Keys": (kms(DATA_CLASSES, OUTCOMES["extraction"] * S3_OPS_PER_INVOICE),
                                               "required", "SOC 2 scope and every DPA"),
    "invocation-log metadata, 90 days (Chapter 44 pool)": (31.15, "required", "audit trail and Chapter 12 ledger"),
    "CloudTrail S3 data events on the invoice bucket": (OUTCOMES["extraction"] * S3_OPS_PER_INVOICE * P["data_event"],
                                                        "required", "who read which invoice"),
    "US-geography inference for Starter tenants (Chapter 29)": (382.0, "required", "DPA v3 until v4 is signed"),
    "VPC endpoints, no public path (Chapters 31, 44)": (154.0 + 20.21, "required", "network policy in the SOC 2 scope"),
    "guardrails: prompt attack + assistant policies (Chapter 30)": (480.0 + 324.0, "justified", 24_000.0),
    "assistant text logged 30 days for the judge (Chapter 43)": (log_text(ASSISTANT_TEXT_GB, 1), "justified", 2_000.0),
    "extraction text logged 7 years": (log_text(EXTRACTION_TEXT_GB, 84), "no",
                                       "copies invoice PII the archive already keeps"),
    "KMS key per tenant, all tenants": (kms(TENANT_COUNT, OUTCOMES["extraction"] * S3_OPS_PER_INVOICE), "no", 500.0),
    "KMS key for CompanyB only (contract)": (kms(1, 0), "tenant ask", "CompanyB's DPA"),
    "Comprehend DetectPiiEntities on all attribution metadata": (comprehend("DetectPiiEntities", REQUESTS), "no", 1_000.0),
    "Comprehend ContainsPiiEntities on a 1% sample": (comprehend("ContainsPiiEntities", REQUESTS * 0.01), "justified",
                                                      300.0),
}


def classify(name):
    usd, cls, why = CONTROLS[name]
    if cls == "required":
        return "non-negotiable"
    if cls == "tenant ask":
        return "absorbed" if usd * 12 < 1_000 else "priced add-on"
    if cls == "justified" and isinstance(why, float) and usd * 12 < why:
        return "fund (pays for itself)"
    return "reject"


def totals():
    funded = {n: v[0] for n, v in CONTROLS.items() if classify(n) != "reject"}
    return sum(funded.values()), funded


def main():
    print("Security and compliance controls, USD per month [prices MEASURED; volumes ILLUSTRATIVE]\n")
    for n, (usd, cls, why) in CONTROLS.items():
        reason = why if isinstance(why, str) else f"avoids ~USD {why:,.0f}/yr"
        print(f"  {n:60s} {usd:9,.2f}   {classify(n):24s} {reason}")
    total, funded = totals()
    print(f"\n  funded controls: USD {total:,.2f}/month = USD {total / OUTCOMES['extraction'] * 1000:.3f} per 1K invoices")
    print(f"  bucket keys save USD {kms(DATA_CLASSES, 4.8e6, False) - kms(DATA_CLASSES, 4.8e6):,.2f}/month of KMS requests")


if __name__ == "__main__":
    main()
