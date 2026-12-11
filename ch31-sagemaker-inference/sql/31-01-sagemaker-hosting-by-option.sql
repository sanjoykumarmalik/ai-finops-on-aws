-- Chapter 31, Query 31.1: SageMaker AI inference spend by hosting option, instance type and endpoint.
-- The option is the usage-type family: Host (real-time), AsyncInf, ServerlessInf / ProvisionedConcurrency,
-- Tsform (batch transform), Hst:Data-Bytes (data processed). line_item_resource_id is the endpoint or
-- transform-job ARN.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
SELECT CASE WHEN line_item_usage_type LIKE '%-Host:%'                    THEN 'real-time'
            WHEN line_item_usage_type LIKE '%-AsyncInf:%'                THEN 'asynchronous'
            WHEN line_item_usage_type LIKE '%-ServerlessInf:%'
              OR line_item_usage_type LIKE '%-ProvisionedConcurrency:%'  THEN 'serverless'
            WHEN line_item_usage_type LIKE '%-Tsform:%'                  THEN 'batch-transform'
            WHEN line_item_usage_type LIKE '%-Hst:Data-Bytes%'           THEN 'data-processed'
            ELSE 'other' END                                             AS hosting_option,
       regexp_extract(line_item_usage_type, ':(.*)$', 1)                 AS instance_or_size,
       regexp_extract(line_item_resource_id, '[^/]+$')                   AS endpoint_or_job,
       ROUND(SUM(line_item_usage_amount), 2)                             AS usage_amount,
       ROUND(SUM(line_item_unblended_cost), 2)                           AS cost_usd
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_product_code = 'AmazonSageMaker'
  AND line_item_line_item_type = 'Usage'
  AND (line_item_usage_type LIKE '%-Host:%' OR line_item_usage_type LIKE '%-AsyncInf:%'
       OR line_item_usage_type LIKE '%-ServerlessInf:%' OR line_item_usage_type LIKE '%-ProvisionedConcurrency:%'
       OR line_item_usage_type LIKE '%-Tsform:%' OR line_item_usage_type LIKE '%-Hst:%')
GROUP BY 1, 2, 3
ORDER BY cost_usd DESC;
