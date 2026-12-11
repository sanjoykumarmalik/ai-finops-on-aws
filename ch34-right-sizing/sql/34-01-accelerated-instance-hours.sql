-- Chapter 34, Query 34.1: accelerated EC2 instance-hours and cost by instance type and owner, to confirm a
-- right-sizing change landed (run for the month before and the month after). Covers g*, p*, inf*, trn* types.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
SELECT regexp_extract(line_item_usage_type, ':(.*)$', 1)                    AS instance_type,
       COALESCE(element_at(tags, 'resourceTags/user:feature'), 'untagged')   AS feature,
       COUNT(DISTINCT line_item_resource_id)                                 AS instances,
       ROUND(SUM(line_item_usage_amount), 1)                                 AS instance_hours,
       ROUND(SUM(line_item_unblended_cost), 2)                               AS cost_usd,
       ROUND(SUM(line_item_unblended_cost) / NULLIF(SUM(line_item_usage_amount), 0), 4) AS usd_per_hour
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_product_code = 'AmazonEC2'
  AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
  AND line_item_usage_type LIKE '%BoxUsage:%'
  AND (regexp_extract(line_item_usage_type, ':(.*)$', 1) LIKE 'g%'
       OR regexp_extract(line_item_usage_type, ':(.*)$', 1) LIKE 'p%'
       OR regexp_extract(line_item_usage_type, ':(.*)$', 1) LIKE 'inf%'
       OR regexp_extract(line_item_usage_type, ':(.*)$', 1) LIKE 'trn%')
GROUP BY 1, 2
ORDER BY cost_usd DESC;
