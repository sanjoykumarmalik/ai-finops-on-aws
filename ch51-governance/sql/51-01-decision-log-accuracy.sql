-- Chapter 51, Query 51.1: did each approved decision do what its decision-log entry said?
-- Compares each feature's mean weekly CPSO in the 4 full weeks after the decision's effective week with the
-- 4 weeks before it, and divides by the expected unit-cost multiplier. ${weekly_table} has one row per feature
-- and week (Query 49.1's `weekly` step); ${decisions_table} is the decision log.
-- A decision is flagged when the realized multiplier misses the expected one by more than ${tolerance}.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH d AS (
  SELECT decision_id, feature, owner, expected_multiplier,
         date_trunc('week', CAST(effective_date AS TIMESTAMP)) AS week0
  FROM ${decisions_table}
),
s AS (
  SELECT d.decision_id,
         AVG(CASE WHEN w.week <  d.week0 AND w.week >= d.week0 - INTERVAL '28' DAY THEN w.cpso END) AS before_cpso,
         AVG(CASE WHEN w.week >  d.week0 AND w.week <= d.week0 + INTERVAL '28' DAY THEN w.cpso END) AS after_cpso,
         COUNT(CASE WHEN w.week >  d.week0 AND w.week <= d.week0 + INTERVAL '28' DAY THEN 1 END) AS weeks_after
  FROM d JOIN ${weekly_table} w ON w.feature = d.feature
  GROUP BY 1
)
SELECT d.decision_id, d.feature, d.owner, d.expected_multiplier,
       ROUND(s.after_cpso / s.before_cpso, 3) AS realized_multiplier,
       ROUND(s.after_cpso / s.before_cpso / d.expected_multiplier - 1, 3) AS miss,
       CASE WHEN s.weeks_after < 4 THEN 'too early'
            WHEN abs(s.after_cpso / s.before_cpso / d.expected_multiplier - 1) > ${tolerance} THEN 'review'
            ELSE 'as expected' END AS status
FROM d JOIN s ON s.decision_id = d.decision_id
ORDER BY d.week0;
