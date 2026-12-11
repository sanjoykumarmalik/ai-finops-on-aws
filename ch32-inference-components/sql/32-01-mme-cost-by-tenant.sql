-- Chapter 32, Query 32.1: allocate a multi-model endpoint's (MME) monthly cost to tenants by invocations.
-- CUR carries cost per endpoint (line_item_resource_id), never per model, so the tenant split comes from the
-- application's request log: ${requests_table}(day DATE, endpoint VARCHAR, target_model VARCHAR, tenant_id VARCHAR,
-- invocations BIGINT, cold_loads BIGINT) - one row per day, endpoint and TargetModel, written by the caller.
-- Allocation: invocation share (Formula 32.2). Cold loads are reported, not charged.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH endpoint_cost AS (
  SELECT regexp_extract(line_item_resource_id, '[^/]+$') AS endpoint,
         SUM(line_item_unblended_cost)                   AS cost_usd
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_product_code = 'AmazonSageMaker'
    AND line_item_line_item_type = 'Usage'
    AND (line_item_usage_type LIKE '%-Host:%' OR line_item_usage_type LIKE '%-Hst:Data-Bytes%')
  GROUP BY 1
), usage AS (
  SELECT endpoint, tenant_id, SUM(invocations) AS invocations, SUM(cold_loads) AS cold_loads
  FROM ${requests_table}
  WHERE CAST(day AS VARCHAR) LIKE '${period}%'
  GROUP BY 1, 2
), totals AS (
  SELECT endpoint, SUM(invocations) AS all_invocations FROM usage GROUP BY 1
)
SELECT u.endpoint,
       u.tenant_id,
       u.invocations,
       u.cold_loads,
       ROUND(1.0 * u.invocations / t.all_invocations, 6)                 AS invocation_share,
       ROUND(c.cost_usd * u.invocations / t.all_invocations, 4)          AS allocated_usd
FROM usage u
JOIN totals t ON t.endpoint = u.endpoint
JOIN endpoint_cost c ON c.endpoint = u.endpoint
ORDER BY allocated_usd DESC;
