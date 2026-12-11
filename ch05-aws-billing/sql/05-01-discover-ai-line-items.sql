-- Chapter 5, Query 5.1: Discover every line item that might belong to an AI workload.
-- Engine: Amazon Athena (Trino dialect) over a CUR 2.0 table created by the
-- AWS Data Exports Athena integration (Chapter 7). Replace ${cur_table} and ${period}.
-- Status: [TESTED-OFFLINE] on DuckDB with synthetic rows (test_sql.py); [UNTESTED] on Athena.
-- Cost: Athena bills USD 5.00 per TB scanned in us-east-1 (AWS Price List, 2026-12-10).
--       Selecting few columns from Parquet with a billing_period filter keeps scans small.
SELECT
    line_item_product_code,
    product_servicecode,
    line_item_usage_type,
    line_item_operation,
    pricing_unit,
    line_item_line_item_type,
    COUNT(*)                              AS line_items,
    SUM(line_item_usage_amount)           AS usage_amount,
    ROUND(SUM(line_item_unblended_cost), 2) AS unblended_cost
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND (
        line_item_product_code IN ('AmazonBedrock', 'AmazonBedrockService',
                                   'AmazonBedrockFoundationModels', 'AmazonSageMaker',
                                   'AmazonTextract', 'AmazonKendra', 'AmazonComprehend',
                                   'AmazonBedrockAgentCore')
     OR product_servicecode    IN ('AmazonBedrock', 'AmazonBedrockService',
                                   'AmazonBedrockFoundationModels', 'AmazonSageMaker')
     OR line_item_usage_type LIKE '%token%'
     OR line_item_usage_type LIKE '%Token%'
     OR line_item_usage_type LIKE '%MP:%'
     OR line_item_usage_type LIKE '%BoxUsage:p%'      -- EC2 P-family GPU instances
     OR line_item_usage_type LIKE '%BoxUsage:g%'      -- EC2 G-family GPU instances
     OR line_item_usage_type LIKE '%BoxUsage:inf%'    -- AWS Inferentia
     OR line_item_usage_type LIKE '%BoxUsage:trn%'    -- AWS Trainium
  )
GROUP BY 1, 2, 3, 4, 5, 6
ORDER BY unblended_cost DESC;
