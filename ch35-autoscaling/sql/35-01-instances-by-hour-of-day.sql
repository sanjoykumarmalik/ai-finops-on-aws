-- Chapter 35, Query 35.1: did the schedule run? Average running instances by weekday/weekend and hour of day
-- (UTC) for one instance type, from an hourly CUR. Expect 2 in business hours and 1 otherwise under policy P2.
-- Requires TIME_GRANULARITY = HOURLY in the CUR 2.0 export (Chapter 7).
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH hourly AS (
  SELECT line_item_usage_start_date                                AS hour_start,
         SUM(line_item_usage_amount)                               AS instance_hours
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_product_code = 'AmazonEC2'
    AND line_item_usage_type LIKE '%BoxUsage:${instance_type}'
  GROUP BY 1
)
SELECT CASE WHEN date_diff('day', DATE '2024-01-01', CAST(hour_start AS DATE)) % 7 >= 5    -- 2024-01-01 was a Monday
            THEN 'weekend' ELSE 'weekday' END                                 AS day_type,
       hour(hour_start)                                                               AS hour_utc,
       ROUND(AVG(instance_hours), 2)                                                  AS avg_instances,
       ROUND(MAX(instance_hours), 2)                                                  AS max_instances
FROM hourly
GROUP BY 1, 2
ORDER BY 1, 2;
