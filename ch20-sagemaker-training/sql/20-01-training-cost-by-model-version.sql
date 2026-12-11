-- Chapter 20, Query 20.1: SageMaker training spend by model_version tag and instance type.
-- Training usage types look like USE1-Train:ml.g6.xlarge (Price List). Compare the result with
-- job_cost.py, which prices the same jobs from DescribeTrainingJob; a gap usually means untagged
-- jobs, or storage and warm-pool time that the per-job view does not see.
-- Status: [TESTED-OFFLINE] on DuckDB with inserted rows; [UNTESTED] on Athena.
SELECT
  COALESCE(element_at(tags, 'resourceTags/model_version'), '(untagged)')   AS model_version,
  regexp_extract(line_item_usage_type, 'Train[^:]*:(.*)$', 1)              AS instance_type,
  COUNT(DISTINCT line_item_resource_id)                                    AS jobs,
  ROUND(SUM(line_item_usage_amount), 3)                                    AS billed_hours,
  ROUND(SUM(line_item_unblended_cost), 2)                                  AS cost
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_product_code = 'AmazonSageMaker'
  AND line_item_usage_type LIKE '%Train%:%'
  AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
GROUP BY 1, 2
ORDER BY cost DESC;
