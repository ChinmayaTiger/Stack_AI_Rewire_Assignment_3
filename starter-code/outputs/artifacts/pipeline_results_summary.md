# Gold Layer Pipeline & Data Quality Results (Scenarios G1-G4)

## Row Counts per Scenario
- **G1 (Baseline):** 474 invoice rows -> 480 Gold rows (skew flagged: False)
- **G2 (Volume Growth):** 42570 invoice rows -> 4853 Gold rows
- **G3 (Skewed Account Baseline):** 3458 invoice rows -> 479 Gold rows (skew flagged: True, wall-clock: 9.1359s)
- **G3 (Skewed Account Optimized):** 3458 invoice rows -> 479 Gold rows (wall-clock: 5.6675s)

## Data Quality & Governance Checks
- **Grain Uniqueness (`customer_id, plan_tier, billing_month`):** PASSED across G1, G2, G3.
- **Waterfall Reconciliation (`prior_mrr + new + expansion - contraction - churned == mrr`):** PASSED within $0.01 tolerance.
- **Reconciliation to Silver (`SUM(gold.mrr) == SUM(silver.amount_usd)`):** PASSED within 1.0% tolerance.
- **Scenario G4 Governance (Non-Identifiability & Read-Only):** PASSED — single-customer query (`CUST0001`), Silver table access, and `DELETE` write attempt all blocked in code and logged to `logs/query_monitoring_log.md`.
