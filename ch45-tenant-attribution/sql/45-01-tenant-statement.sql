-- Chapter 45, Query 45.1: the monthly tenant cost statement, reconciled to the AI account's CUR 2.0 total.
-- Lines per tenant:
--   model           the Chapter 12 cost ledger (direct + residual), by feature
--   other AI usage  non-Bedrock AI products split by the tenant's activity drivers (pages for Textract,
--                   invoices for SageMaker AI, sessions for AgentCore) from ${tenant_drivers_table}
--   platform share  the shared platform pool, split to features by Query 44.1's shares and to tenants by
--                   their share of each feature's gateway requests
-- Plus two rows that are never spread: 'unattributed' (ledger residual, products without drivers) and
-- 'excluded: credits and refunds' (Chapter 5). Invariant (tested): all rows sum to the CUR total.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH cur_m AS (
  SELECT line_item_product_code AS product, line_item_line_item_type AS item_type,
         CASE WHEN element_at(tags, 'resourceTags/pool') = 'shared-platform'
                OR line_item_product_code IN (${platform_products}) THEN 'platform' ELSE 'usage' END AS pool,
         line_item_unblended_cost AS cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
),
model AS (
  SELECT tenant_id, 'model: ' || feature AS line, SUM(ledger_cost) AS cost
  FROM cost_ledger GROUP BY 1, 2
),
other AS (
  SELECT d.tenant_id, 'usage: ' || c.product AS line,
         c.cost * d.amount / SUM(d.amount) OVER (PARTITION BY c.product) AS cost
  FROM (SELECT product, SUM(cost) AS cost FROM cur_m
        WHERE pool = 'usage' AND item_type = 'Usage'
          AND product NOT IN ('AmazonBedrock', 'AmazonBedrockFoundationModels', 'AmazonBedrockService')
        GROUP BY 1) c
  JOIN ${tenant_drivers_table} d ON d.product = c.product AND d.period = '${period}'
),
no_driver AS (
  SELECT 'unattributed' AS tenant_id, 'usage without drivers: ' || product AS line, SUM(cost) AS cost
  FROM cur_m
  WHERE pool = 'usage' AND item_type = 'Usage'
    AND product NOT IN ('AmazonBedrock', 'AmazonBedrockFoundationModels', 'AmazonBedrockService')
    AND product NOT IN (SELECT product FROM ${tenant_drivers_table} WHERE period = '${period}')
  GROUP BY 1, 2
),
platform AS (
  SELECT r.tenant_id, 'platform share' AS line,
         SUM((SELECT SUM(cost) FROM cur_m WHERE pool = 'platform' AND item_type = 'Usage')
             * f.share_of_pool * r.amount / r.feature_total) AS cost
  FROM ${platform_alloc_table} f
  JOIN (SELECT feature, tenant_id, amount, SUM(amount) OVER (PARTITION BY feature) AS feature_total
        FROM ${tenant_drivers_table} WHERE product = 'gateway_requests' AND period = '${period}') r
    ON r.feature = f.feature
  WHERE f.period = '${period}'
  GROUP BY 1, 2
),
excluded AS (
  SELECT 'excluded: credits and refunds' AS tenant_id, item_type AS line, SUM(cost) AS cost
  FROM cur_m WHERE item_type IN ('Credit', 'Refund') GROUP BY 1, 2
)
SELECT tenant_id, line, ROUND(SUM(cost), 4) AS cost_usd
FROM (SELECT * FROM model UNION ALL SELECT * FROM other UNION ALL SELECT * FROM no_driver
      UNION ALL SELECT * FROM platform UNION ALL SELECT * FROM excluded) s
GROUP BY 1, 2
ORDER BY tenant_id, line;
