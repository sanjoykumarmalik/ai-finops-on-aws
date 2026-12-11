-- Chapter 17, Query 17.1: where extraction tokens are spent on outcomes that did not succeed
-- on the model path, by tenant. "Wasted" = tokens on traces whose outcome is not 'Succeeded'
-- (they went to a reviewer or failed) plus the retry attempt of traces that did succeed.
-- Reads the Chapter 12 typed view (bedrock_invocations_v) and the outcomes table, in the ledger database.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH per_trace AS (
  SELECT tenant_id, trace_id,
         COUNT(*)                                   AS attempts,
         SUM(input_tokens)                          AS input_tokens,
         SUM(output_tokens)                         AS output_tokens,
         MIN_BY(input_tokens, event_time)           AS first_attempt_input
  FROM bedrock_invocations_v
  WHERE feature = 'extraction'
    AND substr(CAST(event_time AS VARCHAR), 1, 7) = '${period}'
  GROUP BY 1, 2
), joined AS (
  SELECT p.*, COALESCE(o.status, 'NoOutcome') AS status
  FROM per_trace p
  LEFT JOIN outcomes o ON o.trace_id = p.trace_id
)
SELECT tenant_id,
       COUNT(*)                                                                    AS traces,
       ROUND(AVG(first_attempt_input), 0)                                          AS avg_first_input_tokens,
       ROUND(AVG(CAST(attempts AS DOUBLE)), 4)                                     AS attempts_per_trace,
       SUM(input_tokens + output_tokens)                                           AS total_tokens,
       SUM(CASE WHEN status <> 'Succeeded' THEN input_tokens + output_tokens ELSE 0 END) AS tokens_no_model_success,
       SUM(CASE WHEN status = 'Succeeded' AND attempts > 1
                THEN input_tokens - first_attempt_input ELSE 0 END)               AS retry_input_tokens_on_success,
       ROUND(1.0 * SUM(CASE WHEN status <> 'Succeeded' THEN input_tokens + output_tokens ELSE 0 END)
             / SUM(input_tokens + output_tokens), 4)                               AS waste_share,
       SUM(CASE WHEN status = 'NoOutcome' THEN 1 ELSE 0 END)                       AS traces_without_outcome
FROM joined
GROUP BY 1
ORDER BY waste_share DESC;
