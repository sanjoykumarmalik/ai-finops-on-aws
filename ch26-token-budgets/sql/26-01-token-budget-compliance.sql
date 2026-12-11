-- Chapter 26, Query 26.1: token budget compliance by feature for one month, from the Chapter 12
-- invocation-log view. The budgets are the per-request limits agreed for each transaction type;
-- edit the VALUES list when a budget changes (and say so in the change log).
-- over_budget_cost_share estimates how much of the feature's token spend sits ABOVE budget,
-- priced at ${p_in} and ${p_out} USD per token (the feature's model, Standard tier).
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH budgets (feature, input_budget, output_budget) AS (
  VALUES ('extraction', 4800, 900),
         ('assistant',  3500, 400)
), calls AS (
  SELECT v.feature, v.input_tokens, v.output_tokens, b.input_budget, b.output_budget
  FROM bedrock_invocations_v v
  JOIN budgets b ON b.feature = v.feature
  WHERE v.event_time >= CAST('${period}-01' AS TIMESTAMP)
    AND v.event_time <  CAST('${period}-01' AS TIMESTAMP) + INTERVAL '1' MONTH
)
SELECT feature,
       COUNT(*)                                                                   AS requests,
       MAX(input_budget)                                                          AS input_budget,
       ROUND(AVG(input_tokens), 0)                                                AS avg_input,
       ROUND(AVG(CASE WHEN input_tokens > input_budget THEN 1.0 ELSE 0.0 END), 4)   AS share_over_input,
       MAX(output_budget)                                                         AS output_budget,
       ROUND(AVG(output_tokens), 0)                                               AS avg_output,
       ROUND(AVG(CASE WHEN output_tokens > output_budget THEN 1.0 ELSE 0.0 END), 4) AS share_over_output,
       ROUND(SUM(GREATEST(input_tokens - input_budget, 0) * ${p_in} + GREATEST(output_tokens - output_budget, 0) * ${p_out})
             / SUM(input_tokens * ${p_in} + output_tokens * ${p_out}), 4)        AS over_budget_cost_share
FROM calls
GROUP BY 1
ORDER BY 1;
