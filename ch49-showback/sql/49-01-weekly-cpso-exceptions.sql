-- Chapter 49, Query 49.1: the weekly exception digest. Cost per successful outcome (CPSO) per feature and week,
-- from the Chapter 12 ledger and the outcomes table, compared with the mean of the previous four weeks.
-- Returns only the features whose CPSO moved by at least ${threshold} (as a fraction) with at least USD ${min_cost}
-- of weekly cost: the digest shows exceptions, not everything. Weeks start on Monday in Athena and DuckDB.
-- Success = posted or answered or resolved, including with human review (Chapter 2).
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH cost AS (
  SELECT feature, date_trunc('week', cell_time) AS week, SUM(ledger_cost) AS cost
  FROM ${ledger_table}
  GROUP BY 1, 2
),
ok AS (
  SELECT CASE outcome_type WHEN 'invoice_posted' THEN 'extraction'
                           WHEN 'question_answered' THEN 'assistant'
                           WHEN 'exception_resolved' THEN 'agent' END AS feature,
         date_trunc('week', CAST(event_date AS TIMESTAMP)) AS week, COUNT(*) AS successes
  FROM ${outcomes_table}
  WHERE status IN ('Succeeded', 'HumanReviewed')
  GROUP BY 1, 2
),
weekly AS (
  SELECT c.feature, c.week, c.cost, o.successes, c.cost / o.successes AS cpso
  FROM cost c JOIN ok o ON o.feature = c.feature AND o.week = c.week
),
trend AS (
  SELECT feature, week, cost, successes, cpso,
         AVG(cpso) OVER (PARTITION BY feature ORDER BY week ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING) AS prior_cpso,
         COUNT(cpso) OVER (PARTITION BY feature ORDER BY week ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING) AS prior_weeks
  FROM weekly
)
SELECT feature, CAST(week AS DATE) AS week, ROUND(cost, 2) AS cost_usd, successes,
       ROUND(cpso * 1000, 4) AS cpso_per_1k, ROUND(prior_cpso * 1000, 4) AS prior_cpso_per_1k,
       ROUND(cpso / prior_cpso - 1, 3) AS change
FROM trend
WHERE prior_weeks = 4 AND cost >= ${min_cost} AND abs(cpso / prior_cpso - 1) >= ${threshold}
ORDER BY week DESC, abs(cpso / prior_cpso - 1) DESC;
