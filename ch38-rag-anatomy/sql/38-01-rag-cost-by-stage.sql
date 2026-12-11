-- Chapter 38, Query 38.1: the policy assistant's monthly cost by RAG stage, from CUR 2.0.
-- Stage is decided by product and usage type. Shared resources (the OpenSearch Serverless collection
-- group, the guardrail) are tagged feature=assistant in CompanyASaaSProd; adjust the tag filter to yours.
-- Divide by answered questions (Chapter 11 outcome events) for Formula 38.1.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
SELECT CASE
         WHEN line_item_usage_type LIKE '%TitanEmbedding%'                         THEN 'embed (ingest + query)'
         WHEN line_item_product_code = 'AmazonES' AND line_item_usage_type LIKE '%OCU%'      THEN 'store (OCU)'
         WHEN line_item_product_code = 'AmazonES' AND line_item_usage_type LIKE '%Storage%'  THEN 'store (storage)'
         WHEN line_item_product_code = 'AmazonS3' AND line_item_usage_type LIKE 'Vectors-%'  THEN 'store (S3 Vectors)'
         WHEN line_item_usage_type LIKE '%search_units%'                           THEN 'rerank'
         WHEN line_item_usage_type LIKE '%Knowledge-Base%'                         THEN 'retrieve (managed KB)'
         WHEN line_item_usage_type LIKE '%Guardrail%'                              THEN 'guard'
         WHEN line_item_usage_type LIKE '%-tokens%' OR line_item_usage_type LIKE '%TokenCount%' THEN 'generate'
         ELSE 'other' END                                                           AS stage,
       ROUND(SUM(line_item_unblended_cost), 2)                                      AS cost_usd
FROM ${cur_table}
WHERE billing_period = '${period}'
  AND line_item_line_item_type IN ('Usage', 'SavingsPlanCoveredUsage')
  AND COALESCE(element_at(tags, 'resourceTags/feature'), element_at(tags, 'iamPrincipal/feature')) = 'assistant'
GROUP BY 1
ORDER BY cost_usd DESC;
