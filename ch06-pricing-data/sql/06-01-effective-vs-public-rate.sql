-- Chapter 6, Query 6.1: Effective rate versus public on-demand rate for AI usage types.
-- A gap means a negotiated discount, a Savings Plan or a reservation applies, so the
-- Price List alone would overstate your cost. Use your effective rate in calculators.
-- Uses pricing_public_on_demand_cost and line_item_unblended_cost. If your account has
-- negotiated discounts applied after unblending, repeat with line_item_net_unblended_cost.
-- Status: [TESTED-OFFLINE] on DuckDB with synthetic rows; [UNTESTED] on Athena.
SELECT
  line_item_product_code,
  line_item_usage_type,
  pricing_unit,
  SUM(line_item_usage_amount)                         AS usage_amount,
  ROUND(SUM(pricing_public_on_demand_cost), 4)        AS public_on_demand_cost,
  ROUND(SUM(line_item_unblended_cost), 4)             AS unblended_cost,
  ROUND(1 - SUM(line_item_unblended_cost) / NULLIF(SUM(pricing_public_on_demand_cost), 0), 4) AS effective_discount
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_line_item_type = 'Usage'
  AND line_item_product_code IN ('AmazonBedrock', 'AmazonBedrockService', 'AmazonBedrockFoundationModels', 'AmazonSageMaker')
GROUP BY 1, 2, 3
HAVING SUM(pricing_public_on_demand_cost) > 0
ORDER BY public_on_demand_cost DESC;
