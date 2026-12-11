-- Chapter 28, Query 28.1: how much of each model's Bedrock token spend ran as batch, and what the
-- batch tokens would have cost on demand. Batch usage types end in _Batch-Units (Anthropic models)
-- or -batch (Amazon Nova); Chapter 24 lists the spellings. ${batch_ratio} is the batch price as a
-- share of on-demand (0.5 for every model in the 2026-12-10 snapshot; check yours).
-- Status: [TESTED-OFFLINE] on DuckDB with simulated rows; [UNTESTED] on Athena.
WITH t AS (
  SELECT element_at(product, 'model')                                         AS model,
         CASE WHEN lower(line_item_usage_type) LIKE '%batch%' THEN 1 ELSE 0 END AS is_batch,
         line_item_unblended_cost                                             AS cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND product_product_family = 'Amazon Bedrock'
    AND line_item_line_item_type = 'Usage'
    AND lower(line_item_usage_type) LIKE '%token%'
)
SELECT model,
       ROUND(SUM(cost), 2)                                                     AS token_cost,
       ROUND(SUM(CASE WHEN is_batch = 1 THEN cost ELSE 0 END), 2)              AS batch_cost,
       ROUND(SUM(CASE WHEN is_batch = 1 THEN cost ELSE 0 END) / NULLIF(SUM(cost), 0), 4) AS batch_share,
       ROUND(SUM(CASE WHEN is_batch = 1 THEN cost ELSE 0 END) * (1 / ${batch_ratio} - 1), 2) AS saved_vs_on_demand
FROM t
GROUP BY 1
ORDER BY token_cost DESC;
