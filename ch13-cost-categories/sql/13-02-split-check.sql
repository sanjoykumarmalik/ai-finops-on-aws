-- Chapter 13, Query 13.2: do split rows add up to their parent instances?
-- Split rows are additional records: never add them to the parent's cost in bill totals.
-- Expect split_minus_parent near 0 per node and day (on-demand; Savings Plans and RIs are
-- amortized into split cost, so compare with the parent's effective cost in that case).
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH parent AS (
  SELECT line_item_resource_id AS node, date_trunc('day', line_item_usage_start_date) AS d,
         SUM(line_item_unblended_cost) AS parent_cost
  FROM ${cur_table}
  WHERE billing_period = '${period}' AND line_item_product_code = 'AmazonEC2'
    AND split_line_item_parent_resource_id IS NULL
    AND line_item_resource_id IN (SELECT DISTINCT split_line_item_parent_resource_id FROM ${cur_table}
                                  WHERE billing_period = '${period}' AND split_line_item_parent_resource_id IS NOT NULL)
  GROUP BY 1, 2
), split AS (
  SELECT split_line_item_parent_resource_id AS node, date_trunc('day', line_item_usage_start_date) AS d,
         SUM(split_line_item_split_cost + split_line_item_unused_cost) AS split_total
  FROM ${cur_table}
  WHERE billing_period = '${period}' AND split_line_item_parent_resource_id IS NOT NULL
  GROUP BY 1, 2
)
SELECT p.node, COUNT(*) AS days, ROUND(SUM(p.parent_cost), 2) AS parent_cost,
       ROUND(SUM(s.split_total), 2) AS split_total,
       ROUND(MAX(ABS(s.split_total - p.parent_cost)), 4) AS max_daily_split_minus_parent
FROM parent p JOIN split s ON s.node = p.node AND s.d = p.d
GROUP BY 1;
