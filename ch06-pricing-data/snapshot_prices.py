#!/usr/bin/env python3
"""Snapshot AWS public prices used by the book into a reproducible JSON file.

Chapter 6, "Pricing Data You Can Reproduce".

Source: AWS Price List Bulk API (public, unauthenticated JSON offer files)
  https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json
Docs: https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/using-ppslong.html

Status: [TESTED-OFFLINE] Run by the author on 2026-12-10 against the live public
Bulk API from a machine with no AWS credentials. No AWS account or charges required.

Usage:
  python3 snapshot_prices.py --region us-east-1 --out ../common/pricing/prices-us-east-1.json

The script downloads several MB per service. It keeps only the rows whose
usage type matches the patterns in WATCHLIST, so the output stays small and
diff-able in git. Add patterns as later chapters need them.
"""
import argparse
import datetime as dt
import json
import re
import sys
import urllib.request

BASE = "https://pricing.us-east-1.amazonaws.com"

# offer code -> list of regex patterns matched against the 'usagetype' attribute.
# Region prefix (e.g. USE1-) is added at runtime.
WATCHLIST = {
    # Amazon first-party models (Nova, Titan) and Guardrails
    "AmazonBedrock": [
        r"NovaMicro-(input|output)-tokens(-batch)?$",
        r"NovaLite-(input|output)-tokens(-batch)?$",
        r"NovaPro-(input|output)-tokens(-batch)?$",
        r"Nova2\.0Lite-(input|output)-tokens(-batch|-flex|-priority)?$",
        r"TitanEmbeddingV2-Text-input-tokens$",
        r"Guardrail-ContentPolicyUnitsConsumed$",
        r"Guardrail-SensitiveInformationPolicyPaidUnitsConsumed$",
        r"Guardrail-ContextualGroundingPolicyUnitsConsumed$",
    ],
    # Third-party models sold through AWS Marketplace on Bedrock
    "AmazonBedrockFoundationModels": [
        r"MP:USE1_(InputTokenCount|OutputTokenCount)(_Global)?(_Batch)?-Units$",
        r"MP:USE1_(CacheReadInputTokenCount|CacheWriteInputTokenCount)(_Global)?-Units$",
    ],
    "AmazonSageMaker": [
        r"(Host|Train|Tsform|AsyncInf):ml\.(m5\.large|g5\.xlarge|g5\.2xlarge|g6\.xlarge)$",
    ],
    "AmazonAthena": [r"DataScannedInTB$"],
    "AmazonCloudWatch": [r"DataProcessing-Bytes$", r"TimedStorage-ByteHrs$"],
}

# Only these models are kept from AmazonBedrockFoundationModels (the file is large).
FM_MODELS = {"Claude Haiku 4.5", "Claude Sonnet 4.5"}

REGION_PREFIX = {"us-east-1": "USE1-", "us-west-2": "USW2-", "eu-central-1": "EUC1-"}


def get_json(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    prefix = REGION_PREFIX.get(args.region)
    if not prefix:
        sys.exit(f"Add a usage-type prefix for {args.region} to REGION_PREFIX")

    index = get_json("/offers/v1.0/aws/index.json")
    snapshot = {
        "region": args.region,
        "retrieved_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "price_list_index_publication_date": index.get("publicationDate"),
        "source": BASE + "/offers/v1.0/aws/index.json",
        "currency": "USD",
        "offers": {},
    }

    for offer, patterns in WATCHLIST.items():
        region_index = get_json(index["offers"][offer]["currentRegionIndexUrl"])
        version_url = region_index["regions"][args.region]["currentVersionUrl"]
        doc = get_json(version_url)
        rx = [re.compile(re.escape(prefix) + p) for p in patterns]
        rows = []
        for sku, prod in doc["products"].items():
            attrs = prod.get("attributes", {})
            usagetype = attrs.get("usagetype", "")
            if not any(r.search(usagetype) for r in rx):
                continue
            model = attrs.get("model") or attrs.get("servicename")
            if offer == "AmazonBedrockFoundationModels" and model not in FM_MODELS:
                continue
            for term in doc["terms"].get("OnDemand", {}).get(sku, {}).values():
                for dim in term["priceDimensions"].values():
                    rows.append({
                        "model_or_service": model,
                        "usagetype": usagetype,
                        "unit": dim["unit"],
                        "usd_per_unit": float(dim["pricePerUnit"]["USD"]),
                        "begin_range": dim.get("beginRange"),
                        "description": dim["description"],
                    })
        rows.sort(key=lambda r: (str(r["model_or_service"]), r["usagetype"], str(r["begin_range"])))
        snapshot["offers"][offer] = {"version_url": BASE + version_url, "rows": rows}
        print(f"{offer}: {len(rows)} rows from {version_url}", file=sys.stderr)

    with open(args.out, "w") as f:
        json.dump(snapshot, f, indent=2)
    print(f"wrote {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
