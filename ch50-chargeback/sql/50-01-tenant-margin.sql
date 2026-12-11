-- Chapter 50, Query 50.1: gross margin per tenant and the Formula 50.1 price floor.
-- AI cost from the Chapter 45 tenant statement (all lines except 'unattributed' and excluded credits),
-- human cost (reviews and exception handling) from ${human_table}, revenue and billed outcomes from ${revenue_table}.
-- Flags tenants whose margin is below ${target_margin} or whose price per outcome is below the floor.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH ai AS (
  SELECT tenant_id, SUM(cost) AS ai_cost
  FROM ${statement_table}
  WHERE period = '${period}' AND tenant_id NOT IN ('unattributed', 'excluded: credits and refunds')
  GROUP BY 1
),
m AS (
  SELECT r.tenant_id, r.outcomes, r.revenue_usd, a.ai_cost, h.human_usd,
         a.ai_cost + h.human_usd AS cogs
  FROM ${revenue_table} r
  JOIN ai a ON a.tenant_id = r.tenant_id
  JOIN ${human_table} h ON h.tenant_id = r.tenant_id AND h.period = r.period
  WHERE r.period = '${period}'
)
SELECT tenant_id, outcomes, ROUND(revenue_usd, 2) AS revenue_usd, ROUND(ai_cost, 2) AS ai_cost_usd,
       ROUND(human_usd, 2) AS human_usd, ROUND(1 - cogs / revenue_usd, 4) AS gross_margin,
       ROUND(revenue_usd / outcomes, 4) AS price_per_outcome,
       ROUND(cogs / outcomes / (1 - ${target_margin}), 4) AS floor_per_outcome,
       CASE WHEN 1 - cogs / revenue_usd < ${target_margin} THEN 'below target' ELSE 'ok' END AS status
FROM m
ORDER BY gross_margin;
