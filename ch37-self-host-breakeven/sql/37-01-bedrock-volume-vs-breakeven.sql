-- Chapter 37, Query 37.1: is any open-weight model's Bedrock volume near its self-hosting break-even?
-- Sums input and output tokens and cost per model usage family for the month and converts tokens to
-- request-equivalents of the profile (pricing_unit converts usage to tokens, as in Query 12.1) used in breakeven.py (${in_tok} input, ${out_tok} output).
-- Compare request_equivalents with ${breakeven_requests} from breakeven.py; alert above half of it.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH tokens AS (
  SELECT regexp_extract(line_item_usage_type, '^[A-Z0-9]+-(.*)-(input|output)-tokens', 1)           AS model_family,
         SUM(CASE WHEN line_item_usage_type LIKE '%-input-tokens%'  THEN line_item_usage_amount * per_unit ELSE 0 END) AS input_tokens,
         SUM(CASE WHEN line_item_usage_type LIKE '%-output-tokens%' THEN line_item_usage_amount * per_unit ELSE 0 END) AS output_tokens,
         SUM(line_item_unblended_cost)                                                                AS cost_usd
  FROM (SELECT *, CASE pricing_unit WHEN '1K tokens' THEN 1e3 WHEN '1M tokens' THEN 1e6 ELSE 1 END AS per_unit
        FROM ${cur_table}) c
  WHERE billing_period = '${period}'
    AND line_item_product_code = 'AmazonBedrock'
    AND line_item_line_item_type = 'Usage'
    AND line_item_usage_type LIKE '%gpt-oss-%'
  GROUP BY 1
)
SELECT model_family,
       ROUND(input_tokens, 0)                                                        AS input_tokens,
       ROUND(output_tokens, 0)                                                       AS output_tokens,
       ROUND(cost_usd, 2)                                                            AS cost_usd,
       ROUND(GREATEST(input_tokens / ${in_tok}, output_tokens / ${out_tok}), 0) AS request_equivalents,
       ROUND(GREATEST(input_tokens / ${in_tok}, output_tokens / ${out_tok}) / ${breakeven_requests}, 4)
                                                                                     AS share_of_breakeven
FROM tokens
ORDER BY cost_usd DESC;
