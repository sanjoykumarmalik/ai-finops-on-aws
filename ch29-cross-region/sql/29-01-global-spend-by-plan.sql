-- Chapter 29, Query 29.1: Bedrock token spend by plan and inference scope, with a residency flag.
-- Scope comes from the usage type (_Global, -cross-region-global, _global_ = global profile; see
-- Chapter 24). The plan comes from the iamPrincipal/plan tag (Chapter 9: the session tags of the role
-- that called Bedrock). Plans listed in ${restricted_plans} must have zero global spend; any row with
-- residency_violation = 1 is an incident, not a cost finding.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated rows; [UNTESTED] on Athena.
WITH t AS (
  SELECT COALESCE(element_at(tags, 'iamPrincipal/plan'), 'untagged')                    AS plan,
         CASE WHEN lower(line_item_usage_type) LIKE '%global%' THEN 'global' ELSE 'geographic' END AS scope,
         line_item_unblended_cost                                                      AS cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND product_product_family = 'Amazon Bedrock'
    AND line_item_line_item_type = 'Usage'
    AND lower(line_item_usage_type) LIKE '%token%'
)
SELECT plan,
       scope,
       ROUND(SUM(cost), 2)                                                              AS cost_usd,
       CASE WHEN scope = 'global' AND plan IN (${restricted_plans}) THEN 1 ELSE 0 END   AS residency_violation
FROM t
GROUP BY 1, 2
ORDER BY residency_violation DESC, cost_usd DESC;
