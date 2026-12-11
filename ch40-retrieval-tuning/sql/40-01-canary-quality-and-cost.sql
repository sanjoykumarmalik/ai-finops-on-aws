-- Chapter 40, Query 40.1: compare retrieval configurations in a production canary.
-- ${answers_table}(day DATE, config VARCHAR, questions BIGINT, answered BIGINT, input_tokens BIGINT,
--                  output_tokens BIGINT, rerank_calls BIGINT, grounding_units BIGINT) is written daily by the
-- assistant from its own counters and Chapter 43's sampled judgments ('answered' is the judged-correct
-- estimate scaled to all questions). Prices are parameters, from rag_anatomy.prices().
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH arm AS (
  SELECT config,
         SUM(questions)                                                            AS questions,
         SUM(answered)                                                             AS answered,
         SUM(input_tokens) * ${in_price} + SUM(output_tokens) * ${out_price}
           + SUM(rerank_calls) * ${rerank_price} + SUM(grounding_units) * ${grounding_price}
           + SUM(questions) * ${per_question_fixed}                                AS cost_usd
  FROM ${answers_table}
  WHERE CAST(day AS VARCHAR) LIKE '${period}%'
  GROUP BY 1
)
SELECT config,
       questions,
       ROUND(1.0 * answered / questions, 4)                  AS answer_quality,
       ROUND(cost_usd, 2)                                    AS cost_usd,
       ROUND(1000 * cost_usd / NULLIF(answered, 0), 4)       AS usd_per_1k_answered
FROM arm
ORDER BY usd_per_1k_answered;
