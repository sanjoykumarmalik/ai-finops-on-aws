-- Chapter 36, Query 36.1: Savings Plan utilization (per plan) and coverage of accelerated and SageMaker AI usage.
-- Utilization: SavingsPlanRecurringFee rows carry the commitment to date and the part used.
-- Coverage: on-demand-equivalent cost (pricing_public_on_demand_cost) of SavingsPlanCoveredUsage over all
-- eligible usage of the same scope. Scope here: EC2 g6 family and all SageMaker AI instance usage.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH util AS (
  SELECT savings_plan_savings_plan_a_r_n                                     AS plan_arn,
         SUM(savings_plan_total_commitment_to_date)                          AS commitment_usd,
         SUM(savings_plan_used_commitment)                                   AS used_usd
  FROM ${cur_table}
  WHERE billing_period = '${period}' AND line_item_line_item_type = 'SavingsPlanRecurringFee'
  GROUP BY 1
), scoped AS (
  SELECT CASE WHEN line_item_product_code = 'AmazonSageMaker' THEN 'sagemaker'
              ELSE 'ec2-' || regexp_extract(line_item_usage_type, 'BoxUsage:([a-z0-9]+)\.', 1) END AS scope,
         line_item_line_item_type                                                             AS kind,
         pricing_public_on_demand_cost                                                        AS od_cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage')
    AND ((line_item_product_code = 'AmazonEC2' AND line_item_usage_type LIKE '%BoxUsage:g6.%')
      OR (line_item_product_code = 'AmazonSageMaker' AND (line_item_usage_type LIKE '%-Host:%'
          OR line_item_usage_type LIKE '%-AsyncInf:%' OR line_item_usage_type LIKE '%-Tsform:%')))
)
SELECT 'utilization' AS measure, plan_arn AS subject,
       ROUND(commitment_usd, 2) AS denominator_usd, ROUND(used_usd, 2) AS numerator_usd,
       ROUND(used_usd / NULLIF(commitment_usd, 0), 4) AS ratio
FROM util
UNION ALL
SELECT 'coverage', scope,
       ROUND(SUM(od_cost), 2),
       ROUND(SUM(CASE WHEN kind = 'SavingsPlanCoveredUsage' THEN od_cost ELSE 0 END), 2),
       ROUND(SUM(CASE WHEN kind = 'SavingsPlanCoveredUsage' THEN od_cost ELSE 0 END) / NULLIF(SUM(od_cost), 0), 4)
FROM scoped
GROUP BY 2
ORDER BY 1, 2;
