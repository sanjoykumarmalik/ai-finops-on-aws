-- Chapter 29, Query 29.2: does each inference profile bill at the rate this book assumes?
-- Chapter 6 maps the us. geographic profile to the Price List's Regional rows and the global. profile
-- to its Global rows. CUR 2.0 records the profile in line_item_resource_id and the rate in the usage
-- type, so the mapping can be checked line by line. Application inference profiles (Chapter 10) show
-- as 'application-profile': their scope is that of the profile they were copied from.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated rows; [UNTESTED] on Athena.
WITH t AS (
  SELECT CASE WHEN line_item_resource_id LIKE '%:inference-profile/global.%' THEN 'global'
              WHEN line_item_resource_id LIKE '%:inference-profile/%'        THEN 'geographic'
              WHEN line_item_resource_id LIKE '%:application-inference-profile/%' THEN 'application-profile'
              ELSE 'in-region-or-other' END                                                   AS profile_scope,
         CASE WHEN lower(line_item_usage_type) LIKE '%global%' THEN 'global' ELSE 'regional' END AS billed_rate,
         line_item_unblended_cost                                                             AS cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND product_product_family = 'Amazon Bedrock'
    AND line_item_line_item_type = 'Usage'
    AND lower(line_item_usage_type) LIKE '%token%'
)
SELECT profile_scope,
       billed_rate,
       COUNT(*)              AS line_items,
       ROUND(SUM(cost), 2)   AS cost_usd,
       CASE WHEN (profile_scope = 'global' AND billed_rate <> 'global')
              OR (profile_scope = 'geographic' AND billed_rate <> 'regional') THEN 1 ELSE 0 END AS unexpected
FROM t
GROUP BY 1, 2
ORDER BY unexpected DESC, cost_usd DESC;
