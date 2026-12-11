-- Chapter 5, Query 5.3: Amazon SageMaker AI spend by usage family and instance type.
-- Usage types look like USE1-Host:ml.g5.xlarge (real-time hosting), USE1-Train:...,
-- USE1-Tsform:... (batch transform), USE1-AsyncInf:... (asynchronous inference).
-- Status: [TESTED-OFFLINE] on DuckDB with snapshot usage types; [UNTESTED] on Athena.
WITH s AS (
  SELECT
    regexp_replace(line_item_usage_type, '^[A-Z]{3,4}[0-9]-', '') AS ut,
    line_item_resource_id,
    line_item_usage_amount,
    line_item_unblended_cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_product_code = 'AmazonSageMaker'
)
SELECT
  split_part(ut, ':', 1)                     AS usage_family,
  regexp_extract(ut, '(ml\.[a-z0-9]+\.[a-z0-9]+)', 1) AS instance_type,
  COUNT(DISTINCT line_item_resource_id)      AS resources,
  ROUND(SUM(line_item_usage_amount), 2)      AS usage_amount,
  ROUND(SUM(line_item_unblended_cost), 2)    AS unblended_cost
FROM s
GROUP BY 1, 2
ORDER BY unblended_cost DESC;
