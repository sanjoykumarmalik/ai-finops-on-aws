-- Chapter 47, Query 47.1: day-class detector. Each tenant's daily AI cost from the Chapter 12 ledger, compared
-- with the mean of the same weekday over the previous four weeks (needs at least 3 of them). Flags days at or above ${ratio} x baseline
-- with at least USD ${min_excess} of excess. Weekday is computed from a known Monday (2024-01-01) to stay
-- portable between Athena and DuckDB.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH daily AS (
  SELECT tenant_id, CAST(cell_time AS DATE) AS day, SUM(ledger_cost) AS cost
  FROM ${ledger_table}
  WHERE tenant_id <> 'unattributed'
  GROUP BY 1, 2
),
base AS (
  SELECT d.tenant_id, d.day, d.cost, AVG(p.cost) AS baseline, COUNT(p.cost) AS weeks
  FROM daily d
  LEFT JOIN daily p
    ON  p.tenant_id = d.tenant_id
    AND p.day < d.day AND p.day >= d.day - INTERVAL '28' DAY
    AND mod(date_diff('day', DATE '2024-01-01', p.day), 7) = mod(date_diff('day', DATE '2024-01-01', d.day), 7)
  GROUP BY 1, 2, 3
)
SELECT tenant_id, day, ROUND(cost, 2) AS cost_usd, ROUND(baseline, 2) AS baseline_usd,
       ROUND(cost / baseline, 2) AS ratio, ROUND(cost - baseline, 2) AS excess_usd
FROM base
WHERE weeks >= 3 AND cost >= ${ratio} * baseline AND cost - baseline >= ${min_excess}
ORDER BY excess_usd DESC;
