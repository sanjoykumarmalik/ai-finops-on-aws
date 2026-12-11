-- Chapter 33, Query 33.1: GPU cost per 1,000 units of work, by namespace (Formula 33.1, the managed metric).
-- Cost: split cost allocation data for the EKS GPU node (Chapter 13), split cost plus the pod's unused share.
-- Work: ${units_table}(billing_period VARCHAR, namespace VARCHAR, unit VARCHAR, units BIGINT), one row per month
-- and namespace, from the services' own counters (pages laid out, questions reranked, items evaluated).
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH cost AS (
  SELECT element_at(tags, 'resourceTags/aws:eks:namespace')                    AS namespace,
         SUM(split_line_item_split_cost)                                        AS split_cost,
         SUM(split_line_item_unused_cost)                                       AS unused_cost
  FROM ${cur_table}
  WHERE billing_period = '${period}'
    AND split_line_item_parent_resource_id IS NOT NULL
  GROUP BY 1
)
SELECT c.namespace,
       u.unit,
       u.units,
       ROUND(c.split_cost + c.unused_cost, 2)                                   AS gpu_node_cost_usd,
       ROUND(1000 * (c.split_cost + c.unused_cost) / NULLIF(u.units, 0), 4)     AS usd_per_1k_units,
       ROUND(1000 * c.split_cost / NULLIF(u.units, 0), 4)                       AS usd_per_1k_units_excl_idle
FROM cost c
JOIN ${units_table} u ON u.namespace = c.namespace AND u.billing_period = '${period}'
ORDER BY usd_per_1k_units DESC;
