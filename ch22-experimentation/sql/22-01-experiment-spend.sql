-- Chapter 22, Query 22.1: what each experiment has cost so far, across services.
-- An experiment is identified by an `experiment` tag: a resource tag on batch-inference jobs,
-- training jobs and custom models, or an IAM principal (session) tag on the role that runs
-- on-demand evaluation calls (Chapter 10). Spend with neither tag but an eval-like feature is
-- reported as '(untagged-eval)' so missing tags show up.
-- Status: [TESTED-OFFLINE] on DuckDB with inserted rows; [UNTESTED] on Athena.
WITH x AS (
  SELECT
    COALESCE(element_at(tags, 'resourceTags/experiment'), element_at(tags, 'iamPrincipal/experiment'),
             CASE WHEN COALESCE(element_at(tags, 'resourceTags/feature'), element_at(tags, 'iamPrincipal/feature'))
                       IN ('evaluation', 'eval-batch') THEN '(untagged-eval)' END)     AS experiment,
    line_item_product_code                                                             AS service,
    line_item_usage_start_date                                                         AS usage_start,
    line_item_unblended_cost                                                           AS cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage', 'DiscountedUsage')
)
SELECT experiment, service,
       ROUND(SUM(cost), 2)          AS cost,
       MIN(usage_start)             AS first_seen,
       MAX(usage_start)             AS last_seen
FROM x
WHERE experiment IS NOT NULL
GROUP BY 1, 2
ORDER BY 1, cost DESC;
