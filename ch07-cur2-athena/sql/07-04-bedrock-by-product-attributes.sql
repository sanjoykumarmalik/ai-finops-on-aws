-- Chapter 7, Query 7.4: Bedrock cost by provider, model, inference type and feature using the
-- CUR 2.0 'product' map (keys documented for Amazon Bedrock: provider, model, inference_type,
-- feature). Simpler and more robust than parsing usage types (Chapter 5, Query 5.2), which
-- remains useful for tier and routing. product_product_family = 'Amazon Bedrock' covers all
-- Bedrock product codes, including AWS Marketplace models.
-- Status: [TESTED-OFFLINE] on DuckDB; [UNTESTED] on Athena.
SELECT
  element_at(product, 'provider')        AS provider,
  element_at(product, 'model')           AS model,
  element_at(product, 'inference_type')  AS inference_type,
  element_at(product, 'feature')         AS serving_mode,
  line_item_resource_id                  AS inference_profile_or_model_arn,
  ROUND(SUM(line_item_unblended_cost), 4) AS unblended_cost
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND product_product_family = 'Amazon Bedrock'
  AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
GROUP BY 1, 2, 3, 4, 5
ORDER BY unblended_cost DESC;
