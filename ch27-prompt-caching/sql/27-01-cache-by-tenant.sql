-- Chapter 27, Query 27.1: prompt-cache economics by tenant and day, from the Chapter 12
-- invocation-log view. Prices are parameters (USD per token): ${p_in} input, ${p_read} cache read,
-- ${p_write} cache write. saving_usd compares what the cached tokens would have cost uncached with
-- what reads and writes actually cost; it is negative when writes outweigh reads.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
SELECT tenant_id,
       CAST(date_trunc('day', event_time) AS DATE)                                  AS day,
       COUNT(*)                                                                     AS requests,
       SUM(cache_read_tokens)                                                       AS read_tokens,
       SUM(cache_write_tokens)                                                      AS write_tokens,
       ROUND(1.0 * SUM(cache_read_tokens) / NULLIF(SUM(cache_read_tokens + cache_write_tokens), 0), 4) AS hit_share,
       ROUND(SUM(cache_read_tokens + cache_write_tokens) * ${p_in}
             - SUM(cache_read_tokens) * ${p_read} - SUM(cache_write_tokens) * ${p_write}, 4)        AS saving_usd
FROM bedrock_invocations_v
WHERE feature = 'extraction'
  AND substr(CAST(event_time AS VARCHAR), 1, 7) = '${period}'
GROUP BY 1, 2
HAVING SUM(cache_read_tokens + cache_write_tokens) > 0
ORDER BY saving_usd ASC;
