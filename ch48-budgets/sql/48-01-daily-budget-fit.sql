-- Chapter 48, Query 48.1: how often would a daily AI cost budget at k x a normal day have fired?
-- Daily Bedrock token spend per linked account (public on-demand cost, as AI cost budgets count it), compared with
-- the mean of the previous 28 days. Counts days at or above each candidate level. Days that fired because of a real
-- anomaly are true stops; the rest are the FALSE_STOPS of Formula 48.1. Needs at least 14 days of baseline.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH daily AS (
  SELECT line_item_usage_account_id AS account_id, CAST(line_item_usage_start_date AS DATE) AS day,
         SUM(pricing_public_on_demand_cost) AS cost
  FROM ${cur_table}
  WHERE line_item_product_code IN ('AmazonBedrock', 'AmazonBedrockFoundationModels')
    AND line_item_line_item_type = 'Usage'
    AND lower(line_item_usage_type) LIKE '%token%'
  GROUP BY 1, 2
),
base AS (
  SELECT d.account_id, d.day, d.cost, AVG(p.cost) AS baseline, COUNT(p.cost) AS days
  FROM daily d
  JOIN daily p
    ON p.account_id = d.account_id AND p.day < d.day AND p.day >= d.day - INTERVAL '28' DAY
  GROUP BY 1, 2, 3
)
SELECT account_id, COUNT(*) AS days_scored, ROUND(MAX(cost / baseline), 2) AS worst_ratio,
       SUM(CASE WHEN cost >= 1.5 * baseline THEN 1 ELSE 0 END) AS at_1_5x,
       SUM(CASE WHEN cost >= 2 * baseline THEN 1 ELSE 0 END) AS at_2x,
       SUM(CASE WHEN cost >= 3 * baseline THEN 1 ELSE 0 END) AS at_3x,
       SUM(CASE WHEN cost >= 5 * baseline THEN 1 ELSE 0 END) AS at_5x
FROM base
WHERE days >= 14
GROUP BY 1
ORDER BY 1;
