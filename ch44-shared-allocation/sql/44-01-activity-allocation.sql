-- Chapter 44, Query 44.1: activity-based allocation of the shared platform pool to features (Formula 44.1).
-- The pool is every CUR 2.0 line tagged pool=shared-platform, classified into components by product and usage
-- type. Each component is allocated by its own driver from the drivers table that Lab 44.1 writes.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH pool AS (
  SELECT CASE
           WHEN line_item_usage_type LIKE '%Fargate%'                          THEN 'gateway_requests'
           WHEN line_item_product_code = 'AWSELB'                              THEN 'gateway_requests'
           WHEN line_item_usage_type LIKE '%VpcEndpoint%'                      THEN 'gateway_gb'
           WHEN line_item_usage_type LIKE '%NatGateway%'                       THEN 'erp_gb'
           WHEN line_item_product_code = 'AmazonCloudWatch'
                AND (line_item_usage_type LIKE '%DataProcessing-Bytes'
                     OR line_item_usage_type LIKE '%TimedStorage-ByteHrs')     THEN 'log_gb'
           WHEN line_item_product_code = 'AmazonCloudWatch'                    THEN 'metrics'
           WHEN COALESCE(split_line_item_unused_cost, 0) > 0                   THEN 'gpu_requested_hours'
           WHEN element_at(tags, 'resourceTags/feature') = 'evaluation'
             OR element_at(tags, 'iamPrincipal/feature') = 'evaluation'       THEN 'evaluation_usd'
           ELSE 'gateway_requests' END                                         AS driver,
         SUM(CASE WHEN COALESCE(split_line_item_unused_cost, 0) > 0
                  THEN split_line_item_unused_cost ELSE line_item_unblended_cost END) AS cost_usd
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage')
    AND element_at(tags, 'resourceTags/pool') = 'shared-platform'
  GROUP BY 1
),
drv AS (
  SELECT driver, feature, amount, amount / SUM(amount) OVER (PARTITION BY driver) AS share
  FROM ${drivers_table}
  WHERE period = '${period}'
)
SELECT d.feature,
       ROUND(SUM(p.cost_usd * d.share), 2)                                         AS allocated_usd,
       ROUND(SUM(p.cost_usd * d.share) / SUM(SUM(p.cost_usd * d.share)) OVER (), 4) AS share_of_pool
FROM pool p JOIN drv d ON p.driver = d.driver
GROUP BY d.feature
ORDER BY allocated_usd DESC;
