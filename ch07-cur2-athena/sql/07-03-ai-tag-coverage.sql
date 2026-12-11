-- Chapter 7, Query 7.3: What share of AI spend can be attributed to a feature from the bill?
-- "Attributable" = the line item carries resourceTags/feature OR iamPrincipal/feature.
-- Target for CompanyASaaSProd: >= 95% of Bedrock and SageMaker cost (Chapter 9).
-- Status: [TESTED-OFFLINE] on DuckDB; [UNTESTED] on Athena.
SELECT
  line_item_product_code,
  ROUND(SUM(line_item_unblended_cost), 2) AS cost,
  ROUND(SUM(CASE WHEN element_at(tags, 'resourceTags/feature') IS NOT NULL
                   OR element_at(tags, 'iamPrincipal/feature') IS NOT NULL
                 THEN line_item_unblended_cost ELSE 0 END), 2) AS cost_with_feature,
  ROUND(SUM(CASE WHEN element_at(tags, 'resourceTags/feature') IS NOT NULL
                   OR element_at(tags, 'iamPrincipal/feature') IS NOT NULL
                 THEN line_item_unblended_cost ELSE 0 END)
        / NULLIF(SUM(line_item_unblended_cost), 0), 4) AS coverage
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
  AND (product_product_family = 'Amazon Bedrock' OR line_item_product_code = 'AmazonSageMaker')
GROUP BY line_item_product_code
ORDER BY cost DESC;
