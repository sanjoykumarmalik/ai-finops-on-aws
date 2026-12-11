-- Chapter 13, Query 13.1: shared EKS GPU node cost by namespace and feature, from split cost
-- allocation data. Split cost = the pod's allocated share (max of request and use);
-- unused cost = idle capacity spread over pods by their allocation. CompanyASaaSProd charges features
-- the split cost and keeps unused cost in the platform pool as an idle-capacity signal.
-- The tag key spelling for Kubernetes attributes is 'resourceTags/aws:eks:namespace' in the
-- simulated data; list your own keys first:
--   SELECT DISTINCT k FROM ${cur_table} CROSS JOIN UNNEST(map_keys(tags)) AS t(k) WHERE k LIKE '%eks%';
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH pods AS (
  SELECT
    element_at(tags, 'resourceTags/aws:eks:namespace')  AS namespace,
    split_line_item_parent_resource_id                  AS node,
    SUM(split_line_item_split_cost)                     AS split_cost,
    SUM(split_line_item_unused_cost)                    AS unused_cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND split_line_item_parent_resource_id IS NOT NULL
  GROUP BY 1, 2
), feature_map (namespace, feature) AS (
  VALUES ('ingest', 'extraction'), ('assistant', 'assistant'), ('eval', 'evaluation'),
         ('kube-system', 'shared-platform')
)
SELECT p.namespace,
       COALESCE(m.feature, 'unmapped')                                  AS feature,
       ROUND(SUM(p.split_cost), 2)                                      AS split_cost,
       ROUND(SUM(p.unused_cost), 2)                                     AS unused_cost,
       ROUND(SUM(p.split_cost + p.unused_cost), 2)                      AS total_cost,
       ROUND(SUM(p.unused_cost) / NULLIF(SUM(p.split_cost + p.unused_cost), 0), 3) AS unused_share
FROM pods p LEFT JOIN feature_map m ON m.namespace = p.namespace
GROUP BY 1, 2
ORDER BY total_cost DESC;
