-- Chapter 46, Query 46.1: forecast error by method and horizon, scored against closed months in CUR 2.0.
-- Forecasts come from Lab 46.1's table (one row per method, scope, made_on, target_month).
-- horizon = months between the month the forecast was made in and the target month.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH actual AS (
  SELECT billing_period AS target_month, SUM(line_item_unblended_cost) AS actual_usd
  FROM ${cur_table}
  WHERE line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'Fee')
    AND line_item_usage_account_id = '${ai_account}'
  GROUP BY 1
),
scored AS (
  SELECT f.method, f.scope,
         date_diff('month', CAST(substr(f.made_on, 1, 7) || '-01' AS DATE),
                            CAST(f.target_month || '-01' AS DATE))                 AS horizon,
         (f.forecast - a.actual_usd) / a.actual_usd                                 AS err,
         CASE WHEN a.actual_usd BETWEEN f.low AND f.high THEN 1 ELSE 0 END          AS inside
  FROM ${forecasts_table} f
  JOIN actual a ON a.target_month = f.target_month
)
SELECT method, scope, horizon,
       COUNT(*)                         AS forecasts,
       ROUND(AVG(ABS(err)), 4)          AS mape,
       ROUND(AVG(err), 4)               AS bias,
       ROUND(AVG(inside), 2)            AS interval_coverage
FROM scored
GROUP BY 1, 2, 3
ORDER BY method, scope, horizon;
