#!/usr/bin/env bash
# Lab 32.2: daily cache behaviour of the GL MME. ModelCacheHit (Average = hit ratio), ModelLoadingWaitTime
# (microseconds), LoadedModelCount. Status: [UNTESTED] against AWS.
set -euo pipefail
EP=${1:-companyasaasprod-gl-mme}
START=$(date -u -d '-1 day' +%Y-%m-%dT%H:%M:%SZ); END=$(date -u +%Y-%m-%dT%H:%M:%SZ)
q() { echo "{\"Id\":\"$1\",\"MetricStat\":{\"Metric\":{\"Namespace\":\"AWS/SageMaker\",\"MetricName\":\"$2\",\"Dimensions\":[{\"Name\":\"EndpointName\",\"Value\":\"$EP\"},{\"Name\":\"VariantName\",\"Value\":\"AllTraffic\"}]},\"Period\":86400,\"Stat\":\"$3\"}}"; }
aws cloudwatch get-metric-data --region us-east-1 --start-time "$START" --end-time "$END" \
  --metric-data-queries "[$(q hit ModelCacheHit Average),$(q wait ModelLoadingWaitTime p99),$(q loaded LoadedModelCount Maximum)]" \
  --query 'MetricDataResults[].[Id,Values[0]]' --output table
