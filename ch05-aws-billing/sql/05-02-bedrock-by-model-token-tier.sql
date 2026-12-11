-- Chapter 5, Query 5.2: Amazon Bedrock spend decomposed by model hint, token kind,
-- service tier, and routing, parsed from line_item_usage_type.
-- Usage-type patterns follow "Understanding your Amazon Bedrock Cost and Usage
-- Report data" (Amazon Bedrock User Guide, retrieved 2026-12-10) and the AWS Price
-- List (2026-12-10). AWS Marketplace usage types (MP:...) do not name the model;
-- for those rows use line_item_product_code and line_item_line_item_description.
-- Status: [TESTED-OFFLINE] on DuckDB against every Bedrock usage type in the
-- 2026-12-10 price snapshot; [UNTESTED] on Athena.
WITH b AS (
  SELECT
    line_item_product_code,
    line_item_usage_type,
    line_item_line_item_description,
    line_item_usage_amount,
    line_item_unblended_cost,
    regexp_replace(line_item_usage_type, '^[A-Z]{3,4}[0-9]-', '') AS ut,          -- strip Region prefix
    replace(lower(regexp_replace(line_item_usage_type, '^[A-Z]{3,4}[0-9]-', '')), '_', '-') AS n  -- normalized
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_product_code IN ('AmazonBedrock', 'AmazonBedrockService', 'AmazonBedrockFoundationModels')
    AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
)
SELECT
  line_item_product_code,
  CASE
    WHEN ut LIKE 'MP:%' THEN '(marketplace: see product code/description)'
    ELSE regexp_extract(ut, '^(.*?)-(mantle-)?(input|output|cache|Customization|Guardrail|RFT)', 1)
  END AS model_hint,
  CASE
    WHEN n LIKE '%cache-read%'  OR n LIKE '%cacheread%'                         THEN 'cache_read'
    WHEN n LIKE '%cache-write%' OR n LIKE '%cachewrite%'                        THEN 'cache_write'
    WHEN n LIKE '%reserved%' AND n LIKE '%tpm%'                                 THEN 'reserved_tpm_hours'
    WHEN n LIKE '%provisionedthroughput%' OR n LIKE '%modelunits%'              THEN 'provisioned_model_units'
    WHEN n LIKE '%input-token%' OR n LIKE '%inputtokencount%' OR n LIKE '%batchinputtokens%' THEN 'input'
    WHEN n LIKE '%output-token%' OR n LIKE '%outputtokencount%' OR n LIKE '%batchoutputtokens%' THEN 'output'
    WHEN n LIKE '%custommodelimport%'                                           THEN 'custom_model_import'
    WHEN n LIKE '%guardrail%'                                                   THEN 'guardrail'
    WHEN n LIKE '%dataautomation%'                                              THEN 'data_automation'
    WHEN n LIKE '%grounding%' OR n LIKE '%web-search%' OR n LIKE '%flows%'
      OR n LIKE '%prompt-routing%' OR n LIKE '%generatesql%' OR n LIKE '%optimizeprompt%' THEN 'feature_requests'
    WHEN n LIKE '%customization%' OR n LIKE '%rft%' OR n LIKE '%training%'      THEN 'customization'
    WHEN n LIKE '%image%' OR n LIKE '%video%' OR n LIKE '%audio%' OR n LIKE '%speech%'
      OR n LIKE 'novacanvas%' OR n LIKE 'novareel%'                             THEN 'media'
    ELSE 'other'          -- review these rows by hand; new usage types appear often
  END AS token_kind,
  CASE
    WHEN n LIKE '%batch%'      THEN 'batch'
    WHEN n LIKE '%flex%'       THEN 'flex'
    WHEN n LIKE '%priority%'   THEN 'priority'
    WHEN n LIKE '%ultrafast%'  THEN 'ultrafast'
    WHEN n LIKE '%reserved%'   THEN 'reserved'
    WHEN n LIKE '%provisioned%' OR n LIKE '%modelunits%' THEN 'provisioned'
    ELSE 'standard'
  END AS tier,
  CASE
    WHEN n LIKE '%global%' THEN 'global'
    ELSE 'regional_or_geo'
  END AS routing,
  CASE WHEN n LIKE '%long-ctx%' OR n LIKE '%long-context%' OR n LIKE '%longcontext%' THEN 'long' ELSE 'standard' END AS context_band,
  SUM(line_item_usage_amount)              AS usage_amount,
  ROUND(SUM(line_item_unblended_cost), 4)  AS unblended_cost
FROM b
GROUP BY 1, 2, 3, 4, 5, 6
ORDER BY unblended_cost DESC;
