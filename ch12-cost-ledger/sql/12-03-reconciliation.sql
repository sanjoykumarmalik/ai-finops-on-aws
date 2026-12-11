-- Chapter 12, Query 12.3: reconcile the ledger to the bill, per model and feature.
-- Run after 12-01 and 12-02. A healthy month: ledger_minus_bill = 0.00, token_coverage >= 0.99,
-- unattributed_share < 1 percent.
-- Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.
WITH bill AS (
  SELECT model_key, feature, SUM(bill_cost) AS bill_cost,
         SUM(billed_tokens) AS billed_tokens, SUM(log_tokens) AS log_tokens
  FROM ledger_cells GROUP BY 1, 2
), ledger AS (
  SELECT model_key, feature, SUM(ledger_cost) AS ledger_cost,
         SUM(CASE WHEN tenant_id = 'unattributed' THEN ledger_cost ELSE 0 END) AS unattributed_cost,
         SUM(residual_cost) AS residual_spread
  FROM cost_ledger GROUP BY 1, 2
)
SELECT b.model_key, b.feature,
       ROUND(b.bill_cost, 2)                                        AS bill_cost,
       ROUND(l.ledger_cost, 2)                                      AS ledger_cost,
       ROUND(l.ledger_cost - b.bill_cost, 2)                        AS ledger_minus_bill,
       ROUND(b.log_tokens / NULLIF(b.billed_tokens, 0), 4)          AS token_coverage,
       ROUND(l.residual_spread, 2)                                  AS residual_spread,
       ROUND(l.unattributed_cost / NULLIF(b.bill_cost, 0), 4)       AS unattributed_share
FROM bill b JOIN ledger l ON l.model_key = b.model_key AND l.feature = b.feature
ORDER BY bill_cost DESC;
