-- Chapter 7, Query 7.1: Is the CUR 2.0 table complete and fresh?
-- One row per billing period: rows, cost, the latest usage hour delivered.
-- Status: [TESTED-OFFLINE] on DuckDB; [UNTESTED] on Athena.
SELECT
  billing_period,
  COUNT(*)                                   AS line_items,
  ROUND(SUM(line_item_unblended_cost), 2)    AS unblended_cost,
  MIN(line_item_usage_start_date)            AS first_usage_hour,
  MAX(line_item_usage_start_date)            AS last_usage_hour,
  COUNT(DISTINCT line_item_usage_account_id) AS accounts
FROM ${cur_table}
GROUP BY billing_period
ORDER BY billing_period DESC;
