-- Chapter 10, Query 10.1: How is each Bedrock dollar attributed from the bill?
--   tenant_profile : application inference profile with a resourceTags/tenant (exact tenant)
--   principal_tags : caller identity tags (feature and plan known; tenant from telemetry, Chapter 12)
--   principal_only : caller ARN known but no activated principal tags
--   unattributed   : none of the above
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
SELECT
  CASE
    WHEN element_at(tags, 'resourceTags/tenant')  IS NOT NULL THEN 'tenant_profile'
    WHEN element_at(tags, 'iamPrincipal/feature') IS NOT NULL THEN 'principal_tags'
    WHEN line_item_iam_principal IS NOT NULL                  THEN 'principal_only'
    ELSE 'unattributed'
  END                                                AS mechanism,
  COALESCE(element_at(tags, 'resourceTags/feature'), element_at(tags, 'iamPrincipal/feature')) AS feature,
  COALESCE(element_at(tags, 'resourceTags/plan'),    element_at(tags, 'iamPrincipal/plan'))    AS plan,
  element_at(tags, 'resourceTags/tenant')            AS tenant,
  ROUND(SUM(line_item_unblended_cost), 2)            AS cost
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND product_product_family = 'Amazon Bedrock'
  AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
GROUP BY 1, 2, 3, 4
ORDER BY cost DESC;
