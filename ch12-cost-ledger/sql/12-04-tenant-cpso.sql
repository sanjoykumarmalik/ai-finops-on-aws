-- Chapter 12, Query 12.4: model cost per successful outcome by tenant, from the ledger and the
-- outcome events (Chapter 2). Model cost only: Chapters 44 and 45 add the other cost pools.
-- A trace's cost includes all its attempts (retries share the trace ID).
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH trace_cost AS (
  SELECT trace_id, tenant_id, feature, SUM(ledger_cost) AS cost
  FROM cost_ledger
  WHERE tenant_id <> 'unattributed'
  GROUP BY 1, 2, 3
), joined AS (
  SELECT c.tenant_id, c.feature, c.trace_id, c.cost, o.status
  FROM trace_cost c
  LEFT JOIN outcomes o ON o.trace_id = c.trace_id
)
SELECT tenant_id, feature,
       COUNT(*)                                                  AS traces,
       SUM(CASE WHEN status = 'Succeeded' THEN 1 ELSE 0 END)     AS successes,
       SUM(CASE WHEN status IS NULL THEN 1 ELSE 0 END)           AS traces_without_outcome,
       ROUND(SUM(cost), 2)                                       AS model_cost,
       ROUND(SUM(cost) / NULLIF(SUM(CASE WHEN status = 'Succeeded' THEN 1 ELSE 0 END), 0), 6) AS model_cost_per_success
FROM joined
GROUP BY 1, 2
ORDER BY model_cost DESC;
