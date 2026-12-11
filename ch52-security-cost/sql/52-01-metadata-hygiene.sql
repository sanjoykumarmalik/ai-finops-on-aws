-- Chapter 52, Query 52.1: is anything sensitive in the attribution metadata that reached the bill?
-- Scans the month's CUR 2.0 tags (resource tags, IAM principal tags, account tags, cost categories) and the
-- IAM principal column for: keys outside the allowlist ${allowed_keys}, values with an @, values longer than
-- 64 characters, and values with 9 or more digits. Digits are counted with translate() to stay portable.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH kv AS (
  SELECT k, tags[k] AS v, line_item_iam_principal AS principal
  FROM ${cur_table}
  CROSS JOIN UNNEST(map_keys(tags)) AS t(k)
  WHERE billing_period = '${period}'
),
findings AS (
  SELECT 'tag key not allowed' AS finding, k AS item, COUNT(*) AS line_items FROM kv
  WHERE k NOT IN (${allowed_keys}) GROUP BY 1, 2
  UNION ALL
  SELECT 'tag value has @', k, COUNT(*) FROM kv WHERE strpos(v, '@') > 0 GROUP BY 1, 2
  UNION ALL
  SELECT 'tag value too long', k, COUNT(*) FROM kv WHERE length(v) > 64 GROUP BY 1, 2
  UNION ALL
  SELECT 'tag value has 9+ digits', k, COUNT(*) FROM kv
  WHERE length(v) - length(translate(v, '0123456789', '')) >= 9 GROUP BY 1, 2
  UNION ALL
  SELECT 'principal session name has @', 'line_item_iam_principal', COUNT(*) FROM ${cur_table}
  WHERE billing_period = '${period}' AND strpos(line_item_iam_principal, '@') > 0
  HAVING COUNT(*) > 0
)
SELECT finding, item, line_items FROM findings ORDER BY line_items DESC, finding, item;
