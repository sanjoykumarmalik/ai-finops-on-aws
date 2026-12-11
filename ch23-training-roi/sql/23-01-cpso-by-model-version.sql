-- Chapter 23, Query 23.1: cost per successful outcome by model version and week, from the
-- Chapter 12 cost ledger and the outcome events. A model version is the model key of the
-- invocation (inference profile, custom-model deployment or provisioned model ARN suffix).
-- Human review is priced at ${review_cost} per reviewed trace so model and review costs move
-- together; Chapters 44 and 45 add the other cost pools.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH trace_cost AS (
  SELECT trace_id, model_key, MIN(cell_time) AS first_cell, SUM(ledger_cost) AS model_cost
  FROM cost_ledger
  WHERE feature = 'extraction' AND tenant_id <> 'unattributed'
  GROUP BY 1, 2
), joined AS (
  SELECT t.model_key, date_trunc('week', t.first_cell) AS week, t.model_cost, o.status
  FROM trace_cost t
  JOIN outcomes o ON o.trace_id = t.trace_id
)
SELECT model_key                                                         AS model_version,
       CAST(week AS DATE)                                                AS week,
       COUNT(*)                                                          AS traces,
       SUM(CASE WHEN status = 'Succeeded' THEN 1 ELSE 0 END)             AS model_successes,
       SUM(CASE WHEN status = 'HumanReviewed' THEN 1 ELSE 0 END)         AS human_reviewed,
       ROUND(SUM(model_cost), 2)                                         AS model_cost,
       ROUND((SUM(model_cost) + SUM(CASE WHEN status IN ('HumanReviewed', 'Failed') THEN ${review_cost} ELSE 0 END))
             / NULLIF(SUM(CASE WHEN status IN ('Succeeded', 'HumanReviewed') THEN 1 ELSE 0 END), 0), 4)
                                                                         AS cpso_model_plus_review,
       ROUND(1.0 * SUM(CASE WHEN status = 'Succeeded' THEN 1 ELSE 0 END) / COUNT(*), 4) AS model_success_rate
FROM joined
GROUP BY 1, 2
ORDER BY 1, 2;
