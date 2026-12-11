-- Chapter 5, Query 5.4: Bedrock spend by caller identity and principal/resource tags.
-- Requires a CUR 2.0 export created with "Include caller identity (IAM principal)
-- allocation data" and the tags activated as cost allocation tags (Chapter 7, 10).
-- Tag keys in the CUR 2.0 'tags' map carry a source prefix: resourceTags/,
-- iamPrincipal/, accountTag/, costCategory/, userAttribute/ (AWS Data Exports,
-- "Tags column", retrieved 2026-12-10). Run Query 7.2 first to list the keys present.
-- element_at returns NULL for a missing key in Athena; tags['k'] raises an error.
-- Status: [TESTED-OFFLINE] on DuckDB; [UNTESTED] on Athena.
SELECT
  line_item_iam_principal,
  element_at(tags, 'iamPrincipal/plan')     AS plan,
  element_at(tags, 'iamPrincipal/feature')  AS feature,
  element_at(tags, 'resourceTags/tenant')   AS tenant_from_profile,
  ROUND(SUM(line_item_unblended_cost), 4)   AS unblended_cost
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_product_code IN ('AmazonBedrock', 'AmazonBedrockService', 'AmazonBedrockFoundationModels')
GROUP BY 1, 2, 3, 4
ORDER BY unblended_cost DESC;
