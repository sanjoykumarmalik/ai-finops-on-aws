#!/usr/bin/env bash
# Run Query 17.1 on Amazon Athena in the Chapter 12 ledger database and print the result.
# Status: [UNTESTED]. Usage:
#   PERIOD=2026-11 LEDGER_DB=finops_ledger WORKGROUP=finops ./run_query_17.sh
set -euo pipefail
cd "$(dirname "$0")"
REGION=${REGION:-us-east-1}; WORKGROUP=${WORKGROUP:-primary}
: "${PERIOD:?}" "${LEDGER_DB:?}"
q=$(sed -e "s|\${period}|${PERIOD}|g" sql/17-01-token-waste-by-tenant.sql)
qid=$(aws athena start-query-execution --region "$REGION" --work-group "$WORKGROUP" \
      --query-execution-context "Database=${LEDGER_DB}" --query-string "$q" \
      --query QueryExecutionId --output text)
while true; do
  state=$(aws athena get-query-execution --region "$REGION" --query-execution-id "$qid" \
          --query QueryExecution.Status.State --output text)
  [[ "$state" == SUCCEEDED || "$state" == FAILED || "$state" == CANCELLED ]] && break
  sleep 2
done
[[ "$state" == SUCCEEDED ]] || { echo "query $state" >&2; exit 1; }
aws athena get-query-results --region "$REGION" --query-execution-id "$qid" --output table
aws athena get-query-execution --region "$REGION" --query-execution-id "$qid" \
  --query 'QueryExecution.Statistics.DataScannedInBytes' --output text
