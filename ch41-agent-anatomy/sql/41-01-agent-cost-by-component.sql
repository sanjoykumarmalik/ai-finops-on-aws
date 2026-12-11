-- Chapter 41, Query 41.1: the exception agent's monthly cost by component and per resolved exception, from CUR 2.0.
-- AgentCore line items are product AmazonBedrockAgentCore; model tokens are Bedrock line items carrying the
-- agent's IAM principal tag (Chapter 9). Resolved exceptions come from the Chapter 11 outcome table.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH cost AS (
  SELECT CASE
           WHEN line_item_usage_type LIKE '%Runtime:%vCPU%'                 THEN 'runtime vCPU'
           WHEN line_item_usage_type LIKE '%Runtime:%Memory%'               THEN 'runtime memory'
           WHEN line_item_usage_type LIKE '%Gateway:%'                      THEN 'gateway'
           WHEN line_item_usage_type LIKE '%Memory:%'                       THEN 'memory'
           WHEN line_item_usage_type LIKE '%Evaluations:%'                  THEN 'evaluations'
           WHEN line_item_usage_type LIKE '%CacheRead%'
             OR line_item_usage_type LIKE '%cache_read%'                    THEN 'model cached input'
           WHEN line_item_usage_type LIKE '%InputTokenCount%'
             OR line_item_usage_type LIKE '%input_tokens%'                  THEN 'model input'
           WHEN line_item_usage_type LIKE '%OutputTokenCount%'
             OR line_item_usage_type LIKE '%output_tokens%'                 THEN 'model output'
           WHEN line_item_product_code = 'AmazonStates'                     THEN 'workflow (Step Functions)'
           WHEN line_item_product_code = 'AWSLambda'                        THEN 'tools (Lambda)'
           ELSE 'other' END                                                  AS component,
         SUM(line_item_unblended_cost)                                       AS cost_usd
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage')
    AND COALESCE(element_at(tags, 'resourceTags/feature'), element_at(tags, 'iamPrincipal/feature')) = 'exception-agent'
  GROUP BY 1
),
resolved AS (
  SELECT COUNT(*) AS n
  FROM ${outcomes_table}
  WHERE outcome_type = 'exception_resolved' AND succeeded AND billing_period = '${period}'
)
SELECT component,
       ROUND(cost_usd, 2)                                   AS cost_usd,
       ROUND(cost_usd / SUM(cost_usd) OVER (), 4)           AS share,
       ROUND(1000 * cost_usd / NULLIF(resolved.n, 0), 4)    AS usd_per_1k_resolved
FROM cost CROSS JOIN resolved
ORDER BY cost_usd DESC;
