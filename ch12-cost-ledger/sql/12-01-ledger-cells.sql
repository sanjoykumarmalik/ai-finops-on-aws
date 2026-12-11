-- Chapter 12, Query 12.1: ledger cells. One row per (time cell, model, token kind, feature, plan)
-- with the billed cost and tokens from CUR 2.0 and the logged tokens from invocation logs.
--   model_key  : text after the last '/' of the CUR resource ID and of the log modelId, so an
--                inference profile ARN and its ID meet (us.anthropic..., or an application profile ID)
--   token_kind : input | output | cache_read | cache_write | other
--   feature/plan : CUR resource tags first, then IAM principal session tags;
--                  invocation logs: requestMetadata
-- ${grain} is 'hour' for an hourly CUR export, 'day' for a daily one. The offline test uses 'day'.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
CREATE OR REPLACE VIEW ledger_cells AS
WITH bill AS (
  SELECT
    date_trunc('${grain}', line_item_usage_start_date)            AS cell_time,
    regexp_extract(line_item_resource_id, '[^/]+$')               AS model_key,
    CASE
      WHEN lower(line_item_usage_type) LIKE '%cache%read%'  THEN 'cache_read'
      WHEN lower(line_item_usage_type) LIKE '%cache%write%' THEN 'cache_write'
      WHEN lower(line_item_usage_type) LIKE '%input%'       THEN 'input'
      WHEN lower(line_item_usage_type) LIKE '%output%'      THEN 'output'
      ELSE 'other' END                                            AS token_kind,
    COALESCE(element_at(tags, 'resourceTags/feature'), element_at(tags, 'iamPrincipal/feature'), 'untagged') AS feature,
    COALESCE(element_at(tags, 'resourceTags/plan'),    element_at(tags, 'iamPrincipal/plan'),    'untagged') AS plan,
    line_item_unblended_cost                                      AS cost,
    line_item_usage_amount * CASE pricing_unit
      WHEN '1M tokens' THEN 1e6 WHEN '1K tokens' THEN 1e3 ELSE 1 END AS billed_tokens
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND product_product_family = 'Amazon Bedrock'
    AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
),
bill_cells AS (
  SELECT cell_time, model_key, token_kind, feature, plan,
         SUM(cost) AS bill_cost, SUM(billed_tokens) AS billed_tokens
  FROM bill GROUP BY 1, 2, 3, 4, 5
),
logs AS (
  SELECT date_trunc('${grain}', event_time)                      AS cell_time,
         regexp_extract(model_ref, '[^/]+$')                      AS model_key,
         COALESCE(feature, 'untagged') AS feature, COALESCE(plan, 'untagged') AS plan,
         input_tokens, output_tokens, cache_read_tokens, cache_write_tokens
  FROM bedrock_invocations_v
  WHERE event_time >= CAST('${period}-01' AS TIMESTAMP)
    AND event_time <  CAST('${period}-01' AS TIMESTAMP) + INTERVAL '1' MONTH
),
log_cells AS (
  SELECT cell_time, model_key, kind AS token_kind, feature, plan, SUM(tokens) AS log_tokens
  FROM (
    SELECT cell_time, model_key, feature, plan, 'input'       AS kind, input_tokens       AS tokens FROM logs
    UNION ALL SELECT cell_time, model_key, feature, plan, 'output',      output_tokens      FROM logs
    UNION ALL SELECT cell_time, model_key, feature, plan, 'cache_read',  cache_read_tokens  FROM logs
    UNION ALL SELECT cell_time, model_key, feature, plan, 'cache_write', cache_write_tokens FROM logs
  ) u
  WHERE tokens > 0
  GROUP BY 1, 2, 3, 4, 5
)
SELECT
  COALESCE(b.cell_time, l.cell_time)     AS cell_time,
  COALESCE(b.model_key, l.model_key)     AS model_key,
  COALESCE(b.token_kind, l.token_kind)   AS token_kind,
  COALESCE(b.feature, l.feature)         AS feature,
  COALESCE(b.plan, l.plan)               AS plan,
  COALESCE(b.bill_cost, 0)               AS bill_cost,
  COALESCE(b.billed_tokens, 0)           AS billed_tokens,
  COALESCE(l.log_tokens, 0)              AS log_tokens,
  -- effective rate: what one token in this cell actually cost (after any discounts in unblended cost)
  CASE WHEN COALESCE(b.billed_tokens, 0) > 0 THEN b.bill_cost / b.billed_tokens END AS rate_per_token,
  CASE WHEN COALESCE(b.billed_tokens, 0) > 0 THEN COALESCE(l.log_tokens, 0) / b.billed_tokens END AS token_coverage
FROM bill_cells b
FULL OUTER JOIN log_cells l
  ON  b.cell_time = l.cell_time AND b.model_key = l.model_key AND b.token_kind = l.token_kind
  AND b.feature = l.feature AND b.plan = l.plan;
