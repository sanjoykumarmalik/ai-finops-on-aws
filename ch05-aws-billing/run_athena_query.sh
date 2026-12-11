#!/usr/bin/env bash
# Run one of the Chapter 5 SQL files against a CUR 2.0 table in Amazon Athena.
# Status: [UNTESTED]. Usage:
#   CUR_TABLE=cur_db.cur2 PERIOD=2026-11 WORKGROUP=finops ./run_athena_query.sh sql/05-02-bedrock-by-model-token-tier.sql
# The workgroup must have a query result location configured (or set OUTPUT=s3://bucket/prefix/).
set -euo pipefail
SQL_FILE=$1
REGION=${REGION:-us-east-1}
: "${CUR_TABLE:?set CUR_TABLE=database.table}"
: "${PERIOD:?set PERIOD=YYYY-MM}"
WORKGROUP=${WORKGROUP:-primary}
QUERY=$(sed -e "s/\${cur_table}/${CUR_TABLE}/g" -e "s/\${period}/${PERIOD}/g" "$SQL_FILE")
ARGS=(--region "$REGION" --work-group "$WORKGROUP" --query-string "$QUERY")
[[ -n "${OUTPUT:-}" ]] && ARGS+=(--result-configuration "OutputLocation=$OUTPUT")
QID=$(aws athena start-query-execution "${ARGS[@]}" --query QueryExecutionId --output text)
echo "QueryExecutionId: $QID" >&2
while true; do
  STATE=$(aws athena get-query-execution --region "$REGION" --query-execution-id "$QID" \
          --query QueryExecution.Status.State --output text)
  [[ "$STATE" == "SUCCEEDED" || "$STATE" == "FAILED" || "$STATE" == "CANCELLED" ]] && break
  sleep 2
done
aws athena get-query-execution --region "$REGION" --query-execution-id "$QID" \
  --query 'QueryExecution.{State:Status.State,Reason:Status.StateChangeReason,ScannedBytes:Statistics.DataScannedInBytes}' >&2
[[ "$STATE" == "SUCCEEDED" ]] || exit 1
aws athena get-query-results --region "$REGION" --query-execution-id "$QID" \
  --query 'ResultSet.Rows[].Data[].VarCharValue' --output text | paste - - - - - - - - - 2>/dev/null || true
