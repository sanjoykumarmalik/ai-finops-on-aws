-- Chapter 54, Query 54.1: the measured inputs of the worksheet for one month: model cost per feature from the
-- Chapter 12 ledger (direct + residual; unattributed reported on its own row) and successful outcomes per feature.
-- Feed the result to worksheet_inputs.to_overrides() and run worksheet.py --inputs.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH cost AS (
  SELECT COALESCE(feature, 'unattributed') AS feature, SUM(ledger_cost) AS model_cost
  FROM ${ledger_table}
  WHERE cell_time >= TIMESTAMP '${month_start}' AND cell_time < TIMESTAMP '${month_start}' + INTERVAL '1' MONTH
  GROUP BY 1
),
ok AS (
  SELECT CASE outcome_type WHEN 'invoice_posted' THEN 'extraction'
                           WHEN 'question_answered' THEN 'assistant'
                           WHEN 'exception_resolved' THEN 'agent' END AS feature,
         COUNT(*) AS successes
  FROM ${outcomes_table}
  WHERE status IN ('Succeeded', 'HumanReviewed')
    AND event_date >= DATE '${month_start}' AND event_date < DATE '${month_start}' + INTERVAL '1' MONTH
  GROUP BY 1
)
SELECT COALESCE(c.feature, o.feature) AS feature, ROUND(COALESCE(c.model_cost, 0), 2) AS model_cost,
       COALESCE(o.successes, 0) AS successes
FROM cost c FULL OUTER JOIN ok o ON o.feature = c.feature
ORDER BY 1;
