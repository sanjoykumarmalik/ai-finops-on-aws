#!/usr/bin/env bash
# Run the Chapter 12 ledger queries on Amazon Athena, in order.
# Status: [UNTESTED]. Usage:
#   CUR_TABLE=cur2.companyasaasprod_cur PERIOD=2026-11 LEDGER_DB=finops_ledger WORKGROUP=finops \
#   LOG_BUCKET=companyasaasprod-bedrock-logs-222233334444 LOG_PREFIX=invocations ACCOUNT_ID=222233334444 \
#   ./run_ledger_athena.sh
# Optional: GRAIN=hour (default) MIN_COVERAGE=0.99 (default) REGION=us-east-1 OUTPUT=s3://bucket/prefix/
# Each SQL file is one statement. Only the named placeholders below are substituted; ${dt} in the
# partition-projection template is left for Athena.
set -euo pipefail
cd "$(dirname "$0")"
REGION=${REGION:-us-east-1}; WORKGROUP=${WORKGROUP:-primary}
GRAIN=${GRAIN:-hour}; MIN_COVERAGE=${MIN_COVERAGE:-0.99}
: "${CUR_TABLE:?}" "${PERIOD:?}" "${LEDGER_DB:?}" "${LOG_BUCKET:?}" "${LOG_PREFIX:?}" "${ACCOUNT_ID:?}"

run() {
  local q
  q=$(sed -e "s|\${cur_table}|${CUR_TABLE}|g" -e "s|\${period}|${PERIOD}|g" \
          -e "s|\${grain}|${GRAIN}|g" -e "s|\${min_coverage}|${MIN_COVERAGE}|g" \
          -e "s|\${log_db}|${LEDGER_DB}|g" -e "s|\${log_bucket}|${LOG_BUCKET}|g" \
          -e "s|\${log_prefix}|${LOG_PREFIX}|g" -e "s|\${account_id}|${ACCOUNT_ID}|g" "$1")
  local args=(--region "$REGION" --work-group "$WORKGROUP" --query-string "$q"
              --query-execution-context "Database=${LEDGER_DB}")
  [[ -n "${OUTPUT:-}" ]] && args+=(--result-configuration "OutputLocation=$OUTPUT")
  local qid state
  qid=$(aws athena start-query-execution "${args[@]}" --query QueryExecutionId --output text)
  while true; do
    state=$(aws athena get-query-execution --region "$REGION" --query-execution-id "$qid" \
            --query QueryExecution.Status.State --output text)
    [[ "$state" == SUCCEEDED || "$state" == FAILED || "$state" == CANCELLED ]] && break
    sleep 2
  done
  echo "$1: $state" >&2
  [[ "$state" == SUCCEEDED ]] || { aws athena get-query-execution --region "$REGION" --query-execution-id "$qid" \
      --query QueryExecution.Status.StateChangeReason --output text >&2; exit 1; }
  case "$1" in *12-03*|*12-04*)
    aws athena get-query-results --region "$REGION" --query-execution-id "$qid" \
      --query 'ResultSet.Rows[].Data[].VarCharValue' --output text ;;
  esac
}

aws athena start-query-execution --region "$REGION" --work-group "$WORKGROUP" \
  --query-string "CREATE DATABASE IF NOT EXISTS ${LEDGER_DB}" --output text > /dev/null
for f in sql/12-00a-*.sql sql/12-00b-*.sql sql/12-01-*.sql sql/12-02-*.sql sql/12-03-*.sql sql/12-04-*.sql; do
  run "$f"
done
