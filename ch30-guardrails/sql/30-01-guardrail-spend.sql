-- Chapter 30, Query 30.1: guardrail spend by policy for one month, and as a share of Bedrock token
-- spend. Guardrail usage types are USE1-Guardrail-<Policy>UnitsConsumed (guardrail resources) and
-- USE1-GuardrailChecks-<Check>CheckUnitsConsumed (InvokeGuardrailChecks). Free units (word filters,
-- regex PII) appear with zero cost and still show how much text the guardrail evaluated.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated rows; [UNTESTED] on Athena.
WITH b AS (
  SELECT line_item_usage_type AS ut, line_item_usage_amount AS amount, line_item_unblended_cost AS cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND product_product_family = 'Amazon Bedrock'
    AND line_item_line_item_type = 'Usage'
), tokens AS (
  SELECT SUM(cost) AS token_cost FROM b WHERE lower(ut) LIKE '%token%'
)
SELECT regexp_replace(ut, '^[A-Z0-9]+-', '')                         AS policy,
       ROUND(SUM(amount), 0)                                         AS units,
       ROUND(SUM(cost), 2)                                           AS cost_usd,
       ROUND(SUM(cost) / NULLIF(MAX(tokens.token_cost), 0), 4)       AS share_of_token_spend
FROM b CROSS JOIN tokens
WHERE ut LIKE '%Guardrail%'
GROUP BY 1
ORDER BY cost_usd DESC;
