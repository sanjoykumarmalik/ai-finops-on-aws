-- Chapter 13, Query 13.3: cost by companyasaasprod-cost-pool category, before and after the
-- PROPORTIONAL split of shared-platform across the direct pools. AWS shows split charges only on
-- the Cost Categories details page, so the ledger recomputes them here.
-- Proportional = each target's share of the targets' combined cost (AWS Billing User Guide).
-- Split rows are excluded so that container cost is not counted twice.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH pool AS (
  SELECT COALESCE(element_at(cost_category, 'companyasaasprod-cost-pool'), 'uncategorized') AS pool,
         SUM(line_item_unblended_cost) AS cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
    AND split_line_item_parent_resource_id IS NULL
  GROUP BY 1
), shared AS (
  SELECT COALESCE(SUM(cost), 0) AS shared_cost FROM pool WHERE pool = 'shared-platform'
), targets AS (
  SELECT SUM(cost) AS target_cost FROM pool WHERE pool IN ('direct-model', 'direct-compute', 'data')
)
SELECT p.pool,
       ROUND(p.cost, 2) AS cost_before_split,
       ROUND(CASE
         WHEN p.pool = 'shared-platform' THEN 0
         WHEN p.pool IN ('direct-model', 'direct-compute', 'data')
           THEN p.cost + s.shared_cost * p.cost / t.target_cost
         ELSE p.cost END, 2) AS cost_after_split
FROM pool p CROSS JOIN shared s CROSS JOIN targets t
ORDER BY cost_before_split DESC;
