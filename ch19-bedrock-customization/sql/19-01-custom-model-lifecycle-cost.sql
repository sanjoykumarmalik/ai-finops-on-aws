-- Chapter 19, Query 19.1: what each custom model version has cost, by lifecycle stage.
-- Training, storage and custom-model inference are separate usage types; the model_version
-- cost-allocation tag (activated in Billing, Chapter 9) joins them. Rows without the tag are
-- reported as '(untagged)' so a missing tag shows up instead of disappearing.
-- Status: [TESTED-OFFLINE] on DuckDB with inserted rows; [UNTESTED] on Athena.
SELECT
  COALESCE(element_at(tags, 'resourceTags/model_version'), '(untagged)')     AS model_version,
  CASE
    WHEN line_item_usage_type LIKE '%-Customization-Training'
      OR line_item_usage_type LIKE '%-RFT-Training-Hours'                     THEN 'training'
    WHEN line_item_usage_type LIKE '%-Customization-Storage'
      OR line_item_usage_type LIKE '%CustomModelImport-Storage%'              THEN 'storage'
    WHEN line_item_usage_type LIKE '%-tokens-custom-model'                    THEN 'inference'
    ELSE 'other'
  END                                                                        AS stage,
  SUM(line_item_usage_amount)                                                AS usage_amount,
  ROUND(SUM(line_item_unblended_cost), 4)                                    AS cost
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_product_code = 'AmazonBedrock'
  AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
  AND (line_item_usage_type LIKE '%Customization%' OR line_item_usage_type LIKE '%custom-model%'
       OR line_item_usage_type LIKE '%RFT-Training%' OR line_item_usage_type LIKE '%CustomModelImport%')
GROUP BY 1, 2
ORDER BY 1, 2;
