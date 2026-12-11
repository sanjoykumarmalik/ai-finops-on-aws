-- Chapter 25, Query 25.1: cost per successful outcome by route, from the Chapter 12 cost ledger.
-- A trace's route is the models that served it, in order: one model means no escalation; two
-- models (first>retry) mean an escalation. CompanyASaaSProd allows one retry, so a trace has at most two.
-- Human review is priced at ${review_cost} per reviewed trace, so the route that saves tokens but
-- sends more invoices to people shows up as more expensive.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated rows; [UNTESTED] on Athena.
WITH calls AS (
  SELECT trace_id, model_key, MIN(cell_time) AS first_seen, SUM(ledger_cost) AS cost
  FROM cost_ledger
  WHERE feature = 'extraction' AND tenant_id <> 'unattributed'
  GROUP BY 1, 2
), traces AS (
  SELECT trace_id,
         CASE WHEN COUNT(*) = 1 THEN min_by(model_key, first_seen)
              ELSE min_by(model_key, first_seen) || '>' || max_by(model_key, first_seen) END AS route,
         SUM(cost) AS model_cost
  FROM calls
  GROUP BY 1
)
SELECT t.route,
       COUNT(*)                                                                  AS traces,
       ROUND(1.0 * SUM(CASE WHEN o.status = 'HumanReviewed' THEN 1 ELSE 0 END) / COUNT(*), 4) AS review_rate,
       ROUND(SUM(t.model_cost) / COUNT(*), 6)                                    AS model_cost_per_trace,
       ROUND((SUM(t.model_cost) + SUM(CASE WHEN o.status IN ('HumanReviewed', 'Failed') THEN ${review_cost} ELSE 0 END))
             / NULLIF(SUM(CASE WHEN o.status IN ('Succeeded', 'HumanReviewed') THEN 1 ELSE 0 END), 0), 4)
                                                                                 AS cpso_model_plus_review
FROM traces t
JOIN outcomes o ON o.trace_id = t.trace_id
GROUP BY 1
ORDER BY traces DESC;
