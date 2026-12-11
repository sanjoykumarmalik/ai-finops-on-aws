#!/usr/bin/env bash
# Chapter 8, Lab 8.1 step 2: list Amazon Bedrock tokens-per-minute and requests-per-minute quotas
# for the current account and Region, to compare with quota_headroom.py.
# Status: [UNTESTED]. Permissions: servicequotas:ListServiceQuotas.
set -euo pipefail
REGION=${REGION:-us-east-1}
aws service-quotas list-service-quotas --service-code bedrock --region "$REGION" \
  --query "Quotas[?contains(QuotaName, 'tokens per minute') || contains(QuotaName, 'requests per minute')].[QuotaName,Value,Adjustable]" \
  --output text | grep -iE "${MODEL_FILTER:-haiku 4.5|nova lite|nova micro}" | sort
