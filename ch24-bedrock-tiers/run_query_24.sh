#!/usr/bin/env bash
# Run Query 24.1 on Amazon Athena against the CUR 2.0 table (Chapter 7) and print the result.
# Status: [UNTESTED]. Usage:
#   PERIOD=2026-11 CUR_DB=finops CUR_TABLE=cur2 WORKGROUP=finops ./run_query_24.sh
set -euo pipefail
cd "$(dirname "$0")"
REGION=${REGION:-us-east-1}; WORKGROUP=${WORKGROUP:-primary}
: "${PERIOD:?}" "${CUR_DB:?}" "${CUR_TABLE:?}"
q=$(sed -e "s|\${period}|${PERIOD}|g" -e "s|\${cur_table}|${CUR_TABLE}|g" sql/24-01-bedrock-spend-by-mode.sql)
qid=$(aws athena start-query-execution --region "$REGION" --work-group "$WORKGROUP" \
      --query-execution-context "Database=${CUR_DB}" --query-string "$q" \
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
