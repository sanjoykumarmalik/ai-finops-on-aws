-- Chapter 12, Query 12.2: the transaction cost ledger. One row per (trace, tenant, cell).
--   direct_cost   = logged tokens x the cell's effective rate per billed token
--   residual_cost = the cell's unexplained cost (billed tokens with no log record), spread over the
--                   cell's traces in proportion to their tokens ONLY when the cell's token coverage
--                   is at least ${min_coverage}. Otherwise it stays in the unattributed row.
-- Invariant (tested): SUM(direct_cost + residual_cost) over the ledger + unattributed = Bedrock usage cost.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
CREATE OR REPLACE VIEW cost_ledger AS
WITH logs AS (
  SELECT date_trunc('${grain}', event_time) AS cell_time,
         regexp_extract(model_ref, '[^/]+$') AS model_key,
         COALESCE(feature, 'untagged') AS feature, COALESCE(plan, 'untagged') AS plan,
         COALESCE(tenant_id, 'unknown-tenant') AS tenant_id,
         COALESCE(trace_id, request_id) AS trace_id,
         input_tokens, output_tokens, cache_read_tokens, cache_write_tokens
  FROM bedrock_invocations_v
  WHERE event_time >= CAST('${period}-01' AS TIMESTAMP)
    AND event_time <  CAST('${period}-01' AS TIMESTAMP) + INTERVAL '1' MONTH
),
trace_tokens AS (
  SELECT cell_time, model_key, kind AS token_kind, feature, plan, tenant_id, trace_id, SUM(tokens) AS tokens
  FROM (
    SELECT cell_time, model_key, feature, plan, tenant_id, trace_id, 'input' AS kind, input_tokens AS tokens FROM logs
    UNION ALL SELECT cell_time, model_key, feature, plan, tenant_id, trace_id, 'output',      output_tokens      FROM logs
    UNION ALL SELECT cell_time, model_key, feature, plan, tenant_id, trace_id, 'cache_read',  cache_read_tokens  FROM logs
    UNION ALL SELECT cell_time, model_key, feature, plan, tenant_id, trace_id, 'cache_write', cache_write_tokens FROM logs
  ) u
  WHERE tokens > 0
  GROUP BY 1, 2, 3, 4, 5, 6, 7
),
priced AS (
  SELECT t.*, c.rate_per_token, c.token_coverage, c.bill_cost, c.log_tokens,
         CASE WHEN c.rate_per_token IS NULL THEN 0 ELSE t.tokens * c.rate_per_token END AS direct_cost,
         CASE WHEN c.token_coverage >= ${min_coverage} AND c.log_tokens > 0
              THEN (c.bill_cost - c.log_tokens * c.rate_per_token) * t.tokens / c.log_tokens
              ELSE 0 END AS residual_cost
  FROM trace_tokens t
  JOIN ledger_cells c
    ON  c.cell_time = t.cell_time AND c.model_key = t.model_key AND c.token_kind = t.token_kind
    AND c.feature = t.feature AND c.plan = t.plan
)
SELECT cell_time, model_key, token_kind, feature, plan, tenant_id, trace_id, tokens,
       direct_cost, residual_cost, direct_cost + residual_cost AS ledger_cost
FROM priced
UNION ALL
-- The unattributed row per cell: cost in cells with no log tokens, or below the coverage threshold
SELECT cell_time, model_key, token_kind, feature, plan, 'unattributed', NULL, 0,
       0, 0,
       CASE WHEN log_tokens = 0 OR rate_per_token IS NULL THEN bill_cost
            WHEN token_coverage < ${min_coverage} THEN bill_cost - log_tokens * rate_per_token
            ELSE 0 END
FROM ledger_cells
WHERE bill_cost <> 0
  AND (log_tokens = 0 OR rate_per_token IS NULL OR token_coverage < ${min_coverage});
