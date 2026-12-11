-- Chapter 39, Query 39.1: vector store cost per month and per 1,000 queries, by store family.
-- Families: OpenSearch Serverless (OCU + managed storage), S3 Vectors, Aurora Serverless v2, Bedrock Managed
-- Knowledge Base. Query counts come from ${queries_table}(billing_period, store, queries), written from the
-- retriever's own counter (CloudWatch for OpenSearch and S3 Vectors does not split by feature).
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH cost AS (
  SELECT CASE
           WHEN line_item_product_code = 'AmazonES' AND (line_item_usage_type LIKE '%OCU%'
                OR line_item_usage_type LIKE '%StorageUsedIn%')                      THEN 'opensearch-serverless'
           WHEN line_item_product_code = 'AmazonS3' AND line_item_usage_type LIKE 'Vectors-%' THEN 's3-vectors'
           WHEN line_item_product_code = 'AmazonRDS' AND line_item_usage_type LIKE 'Aurora:%'  THEN 'aurora'
           WHEN line_item_usage_type LIKE '%Knowledge-Base:%'                             THEN 'managed-kb'
         END                                                AS store,
         SUM(line_item_unblended_cost)                      AS cost_usd
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage')
    AND COALESCE(element_at(tags, 'resourceTags/feature'), element_at(tags, 'iamPrincipal/feature')) = 'assistant'
  GROUP BY 1
)
SELECT c.store,
       ROUND(c.cost_usd, 2)                                              AS cost_usd,
       q.queries,
       ROUND(1000 * c.cost_usd / NULLIF(q.queries, 0), 4)                AS usd_per_1k_queries
FROM cost c
LEFT JOIN ${queries_table} q ON q.store = c.store AND q.billing_period = '${period}'
WHERE c.store IS NOT NULL
ORDER BY cost_usd DESC;
