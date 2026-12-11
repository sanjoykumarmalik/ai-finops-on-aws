#!/usr/bin/env bash
# Chapter 6, Lab 6.3: AWS Price List Query API from the CLI.
# Status: [UNTESTED]. Requires credentials with pricing:* read actions (iam-policy-lab-6-3.json).
# The Query API is served from a few Regions; us-east-1 is used here.
set -euo pipefail
R=us-east-1

# 1. Which attributes can I filter Bedrock prices on?
aws pricing describe-services --service-code AmazonBedrock --region $R \
  --query 'Services[0].AttributeNames'

# 2. One exact price: Amazon Nova Lite input tokens, on-demand, us-east-1
aws pricing get-products --service-code AmazonBedrock --region $R \
  --filters Type=TERM_MATCH,Field=usagetype,Value=USE1-NovaLite-input-tokens \
  --query 'PriceList[0]' --output text \
| python3 -c 'import json,sys; p=json.loads(sys.stdin.read()); \
  d=[d for t in p["terms"]["OnDemand"].values() for d in t["priceDimensions"].values()][0]; \
  print(p["product"]["attributes"]["usagetype"], d["unit"], d["pricePerUnit"]["USD"], p["publicationDate"])'

# 3. A versioned, citable price list file for a Region (the same file the Bulk API serves)
ARN=$(aws pricing list-price-lists --service-code AmazonSageMaker --currency-code USD \
      --region-code us-east-1 --effective-date "$(date -u +%Y-%m-%d) 00:00" --region $R \
      --query 'PriceLists[0].PriceListArn' --output text)
echo "$ARN"
aws pricing get-price-list-file-url --price-list-arn "$ARN" --file-format json --region $R
