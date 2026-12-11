-- Chapter 18, Query 18.1: is the few-shot prefix actually cached? By feature and day.
-- cache_read_share near 0 with a long static prefix usually means the prefix is under the
-- model's minimum tokens per cache checkpoint (4,096 for Claude Haiku 4.5) or the prefix changes
-- between requests (a timestamp or tenant name inside it).
-- Reads the Chapter 12 typed view. Converse usage.inputTokens excludes cache tokens (Chapter 11),
-- and the view keeps them in separate columns.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
SELECT feature,
       CAST(date_trunc('day', event_time) AS DATE)                               AS day,
       COUNT(*)                                                                  AS requests,
       SUM(input_tokens)                                                         AS uncached_input,
       SUM(cache_read_tokens)                                                    AS cache_read,
       SUM(cache_write_tokens)                                                   AS cache_write,
       ROUND(1.0 * SUM(cache_read_tokens)
             / NULLIF(SUM(input_tokens + cache_read_tokens + cache_write_tokens), 0), 4) AS cache_read_share,
       ROUND(1.0 * SUM(CASE WHEN cache_write_tokens > 0 THEN 1 ELSE 0 END) / COUNT(*), 4) AS write_request_share
FROM bedrock_invocations_v
WHERE substr(CAST(event_time AS VARCHAR), 1, 7) = '${period}'
GROUP BY 1, 2
ORDER BY 1, 2;
