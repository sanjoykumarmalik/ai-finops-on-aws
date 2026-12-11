-- Chapter 55, Query 55.1: what changed? Hourly CUR 2.0 cost in the anomaly window compared with the same hours
-- one week earlier, by product, usage type, IAM principal, tenant tag and resource. The rows with the largest
-- increase are where to look first. CUR lags by up to a day: for the first hours of a SEV1 use the invocation
-- logs (containment.top_principals) instead.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH w AS (
  SELECT CASE WHEN line_item_usage_start_date >= TIMESTAMP '${window_start}' THEN 'now' ELSE 'before' END AS period,
         line_item_product_code AS product, line_item_usage_type AS usage_type,
         COALESCE(line_item_iam_principal, '-') AS principal,
         COALESCE(element_at(tags, 'resourceTags/tenant'), element_at(tags, 'iamPrincipal/tenant'), '-') AS tenant,
         COALESCE(line_item_resource_id, '-') AS resource,
         line_item_unblended_cost AS cost
  FROM ${cur_table}
  WHERE line_item_line_item_type = 'Usage'
    AND ((line_item_usage_start_date >= TIMESTAMP '${window_start}'
          AND line_item_usage_start_date < TIMESTAMP '${window_end}')
      OR (line_item_usage_start_date >= TIMESTAMP '${window_start}' - INTERVAL '7' DAY
          AND line_item_usage_start_date < TIMESTAMP '${window_end}' - INTERVAL '7' DAY))
)
SELECT product, usage_type, principal, tenant, resource,
       ROUND(SUM(CASE WHEN period = 'now' THEN cost ELSE 0 END), 2) AS cost_now,
       ROUND(SUM(CASE WHEN period = 'before' THEN cost ELSE 0 END), 2) AS cost_week_before,
       ROUND(SUM(CASE WHEN period = 'now' THEN cost ELSE -cost END), 2) AS increase
FROM w
GROUP BY 1, 2, 3, 4, 5
HAVING SUM(CASE WHEN period = 'now' THEN cost ELSE -cost END) >= ${min_increase}
ORDER BY increase DESC
LIMIT ${top_n};
