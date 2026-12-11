-- Chapter 24, Query 24.1: Bedrock spend by pricing mode and scope for one billing period.
-- The mode is read from the usage type, which is the only place CUR 2.0 records it:
--   ..._Batch / -batch               batch inference
--   -flex / -priority                Flex and Priority tiers
--   _Reserved_                       Reserved tier (per 1K TPM-hour)
--   -ProvisionedThroughput-          Provisioned Throughput (per model-unit-hour)
--   -custom-model                    on-demand inference on a customized model (Chapter 19)
--   _Global / -cross-region-global / _global_   global cross-Region profile (Chapter 29)
-- Usage-type spellings checked against the Price List, us-east-1, 2026-12-10.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated rows; [UNTESTED] on Athena.
WITH b AS (
  SELECT element_at(product, 'model')                         AS model,
         lower(line_item_usage_type)                          AS ut,
         line_item_usage_amount                               AS amount,
         line_item_unblended_cost                             AS cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND product_product_family = 'Amazon Bedrock'
    AND line_item_line_item_type = 'Usage'
    AND lower(line_item_usage_type) NOT LIKE '%guardrail%'
)
SELECT model,
       CASE WHEN ut LIKE '%reserved%'              THEN 'reserved'
            WHEN ut LIKE '%provisionedthroughput%' THEN 'provisioned'
            WHEN ut LIKE '%batch%'                 THEN 'batch'
            WHEN ut LIKE '%flex%'                  THEN 'flex'
            WHEN ut LIKE '%priority%'              THEN 'priority'
            WHEN ut LIKE '%custom-model%'          THEN 'custom-model'
            ELSE 'standard' END                                    AS mode,
       CASE WHEN ut LIKE '%global%' THEN 'global' ELSE 'geographic' END AS scope,
       ROUND(SUM(cost), 2)                                        AS cost_usd,
       ROUND(SUM(cost) / NULLIF((SELECT SUM(cost) FROM b), 0), 4)  AS share_of_bedrock
FROM b
GROUP BY 1, 2, 3
ORDER BY cost_usd DESC;
