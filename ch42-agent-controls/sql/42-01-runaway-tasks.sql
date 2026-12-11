-- Chapter 42, Query 42.1: how much agent spend sits in long and looping tasks, by exception category.
-- Source: the agent's per-turn model_call records (Chapter 11), exported to S3 and catalogued in Athena,
-- one row per Converse call: session_id, category, turn, input_tokens, output_tokens, cache_read_tokens,
-- tool_name, tool_args_hash. Prices are parameters from agent_controls.prices().
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH turns AS (
  SELECT session_id, category, turn, tool_name, tool_args_hash,
         input_tokens * ${in_price} + output_tokens * ${out_price} + cache_read_tokens * ${cache_read_price} AS usd
  FROM ${calls_table}
  WHERE day BETWEEN DATE '${start_day}' AND DATE '${end_day}'
),
repeats AS (
  SELECT session_id, MAX(n) AS max_repeats
  FROM (SELECT session_id, tool_name, tool_args_hash, COUNT(*) AS n
        FROM turns WHERE tool_name IS NOT NULL GROUP BY 1, 2, 3) AS r
  GROUP BY 1
),
tasks AS (
  SELECT t.session_id, t.category, COUNT(*) AS turns, SUM(t.usd) AS usd,
         COALESCE(MAX(r.max_repeats), 0) AS max_repeats
  FROM turns t LEFT JOIN repeats r ON t.session_id = r.session_id
  GROUP BY 1, 2
)
SELECT category,
       COUNT(*)                                                         AS tasks,
       ROUND(AVG(turns), 1)                                             AS mean_turns,
       MAX(turns)                                                       AS max_turns,
       ROUND(SUM(usd), 2)                                               AS usd,
       ROUND(SUM(CASE WHEN max_repeats >= 3 THEN usd ELSE 0 END) / SUM(usd), 4)          AS share_usd_looping,
       ROUND(SUM(CASE WHEN turns > 2.5 * avg_turns THEN usd ELSE 0 END) / SUM(usd), 4)   AS share_usd_long_tail,
       SUM(CASE WHEN usd > ${budget_usd} THEN 1 ELSE 0 END)                              AS tasks_over_budget
FROM (SELECT tasks.*, AVG(turns) OVER (PARTITION BY category) AS avg_turns FROM tasks) AS x
GROUP BY category
ORDER BY usd DESC;
