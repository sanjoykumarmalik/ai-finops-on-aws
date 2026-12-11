-- Chapter 43, Query 43.1: what evaluation actually costs per evaluated item, by method, from CUR 2.0.
-- Judge model calls carry requestMetadata feature=evaluation and run under the evaluation role, whose IAM
-- principal tag is feature=evaluation (Chapter 9). AgentCore Evaluations line items are product
-- AmazonBedrockAgentCore with usage types containing 'Evaluations:'. Items evaluated per method come from the
-- evaluation results table (one row per verdict). Use the result to settle the pricing-page versus Price List
-- difference for AgentCore Evaluations (Chapter 43.4).
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH cost AS (
  SELECT CASE WHEN line_item_usage_type LIKE '%Evaluations:%' THEN 'agentcore_evaluations'
              ELSE 'judge_model' END                    AS method,
         SUM(line_item_unblended_cost)                  AS cost_usd,
         SUM(CASE WHEN line_item_usage_type LIKE '%Input%' OR line_item_usage_type LIKE '%input%'
                  THEN line_item_usage_amount ELSE 0 END) AS input_units
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_line_item_type = 'Usage'
    AND COALESCE(element_at(tags, 'resourceTags/feature'), element_at(tags, 'iamPrincipal/feature')) = 'evaluation'
  GROUP BY 1
),
items AS (
  SELECT method, COUNT(*) AS evaluated
  FROM ${results_table}
  WHERE billing_period = '${period}'
  GROUP BY 1
)
SELECT c.method,
       ROUND(c.cost_usd, 2)                                  AS cost_usd,
       i.evaluated,
       ROUND(c.cost_usd / NULLIF(i.evaluated, 0), 5)        AS usd_per_item,
       ROUND(c.input_units / NULLIF(i.evaluated, 0), 6)     AS input_units_per_item
FROM cost c LEFT JOIN items i ON c.method = i.method
ORDER BY cost_usd DESC;
