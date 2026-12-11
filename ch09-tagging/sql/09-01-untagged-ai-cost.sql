-- Chapter 9, Query 9.1: The largest AI-related costs that carry no 'feature' key from any source.
-- Fix these first: each row is a resource (or service) to tag, a principal to tag, or a
-- cost that needs an account tag or a cost category because it cannot be resource-tagged.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
SELECT
  line_item_usage_account_id,
  line_item_product_code,
  line_item_resource_id,
  ROUND(SUM(line_item_unblended_cost), 2) AS untagged_cost
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
  AND line_item_product_code IN ('AmazonBedrock', 'AmazonBedrockService', 'AmazonBedrockFoundationModels',
                                 'AmazonSageMaker', 'AmazonTextract', 'AmazonBedrockAgentCore',
                                 'AmazonOpenSearchService', 'AmazonES', 'AmazonKendra')
  AND element_at(tags, 'resourceTags/feature') IS NULL
  AND element_at(tags, 'iamPrincipal/feature') IS NULL
  AND element_at(tags, 'costCategory/feature') IS NULL
GROUP BY 1, 2, 3
ORDER BY untagged_cost DESC
LIMIT 50;
