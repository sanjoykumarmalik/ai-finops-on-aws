-- Chapter 7, Query 7.2: Which tag keys exist in the 'tags' map, and how much cost carries each?
-- Run this before writing any query that reads a tag; keys include their source prefix
-- (resourceTags/, iamPrincipal/, accountTag/, costCategory/, userAttribute/).
-- Status: [TESTED-OFFLINE] on DuckDB; [UNTESTED] on Athena.
SELECT
  t.tag_key,
  COUNT(*)                                AS line_items,
  ROUND(SUM(line_item_unblended_cost), 2) AS unblended_cost_with_key
FROM ${cur_table}
CROSS JOIN UNNEST(map_keys(tags)) AS t (tag_key)
WHERE billing_period = '${period}'
GROUP BY t.tag_key
ORDER BY unblended_cost_with_key DESC;
