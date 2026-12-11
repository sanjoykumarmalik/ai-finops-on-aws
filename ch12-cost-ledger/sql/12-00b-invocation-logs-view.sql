-- Chapter 12, Query 12.0b: typed view over the invocation-log table (run after 12-00a).
-- Status: [UNTESTED] on Athena.
-- The typed view every ledger query reads. The offline tests create a table with the same
-- name and columns (common/synthetic_companyasaasprod.py).
CREATE OR REPLACE VIEW ${log_db}.bedrock_invocations_v AS
SELECT
  from_iso8601_timestamp("timestamp")               AS event_time,
  modelId                                           AS model_ref,
  identity.arn                                      AS principal_arn,
  element_at(requestMetadata, 'tenant_id')          AS tenant_id,
  element_at(requestMetadata, 'plan')               AS plan,
  element_at(requestMetadata, 'feature')            AS feature,
  element_at(requestMetadata, 'trace_id')           AS trace_id,
  COALESCE(input.inputTokenCount, 0)                AS input_tokens,
  COALESCE(output.outputTokenCount, 0)              AS output_tokens,
  requestId                                         AS request_id,
  COALESCE(input.cacheReadInputTokenCount, 0)       AS cache_read_tokens,
  COALESCE(input.cacheWriteInputTokenCount, 0)      AS cache_write_tokens
FROM ${log_db}.bedrock_invocation_logs
WHERE errorCode IS NULL;
