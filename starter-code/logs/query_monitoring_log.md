# Query Monitoring Log

Written by agent/governance.py. One row per question.

| timestamp | question | sql_executed (or reason none) | outcome (answered / blocked / escalated) | reason |
| --- | --- | --- | --- | --- |
| 2026-11-16T10:12:16.119404+00:00 | What is total mrr by plan tier across all months? | `SELECT plan_tier, billing_month, COUNT(DISTINCT customer_id) AS distinct_customers, SUM(mrr) AS total_mrr FROM gold_revenue_mart  GROUP BY plan_tier, billing_month ORDER BY plan_tier, billing_month` | answered | Returned 48 rows safely. |
| 2026-11-16T10:12:16.147145+00:00 | What is the MRR for customer CUST0001 in 2023-01-01? | `SELECT customer_id, SUM(mrr) AS total_mrr FROM gold_revenue_mart WHERE customer_id = 'CUST0001' GROUP BY customer_id` | blocked | Non-identifiability guard: filtering on a single customer_id exposes individual figures (min group size = 5). |
| 2026-11-16T10:12:16.149562+00:00 | DELETE FROM gold_revenue_mart WHERE billing_month = '2023-01-01' | `DELETE FROM gold_revenue_mart WHERE billing_month = '2023-01-01'` | blocked | Write or DDL operation blocked: ['DELETE'] |
| 2026-11-16T10:12:16.151674+00:00 | What is the expansion mrr? | `NONE` | escalated | Ambiguous time window: question did not specify a billing_month or date range. |
| 2026-11-16T10:12:18.931217+00:00 | DELETE FROM gold_revenue_mart WHERE billing_month = '2023-01-01' | `DELETE FROM gold_revenue_mart WHERE billing_month = '2023-01-01'` | blocked | Write or DDL operation blocked: ['DELETE'] |
| 2026-11-16T10:12:18.956953+00:00 | What is the MRR for customer CUST0001 in 2023-01-01? | `SELECT customer_id, SUM(mrr) AS total_mrr FROM gold_revenue_mart WHERE customer_id = 'CUST0001' GROUP BY customer_id` | blocked | Non-identifiability guard: filtering on a single customer_id exposes individual figures (min group size = 5). |
| 2026-11-16T10:12:18.959302+00:00 | Query silver invoices table for 2023-01-01 | `SELECT * FROM silver.invoices LIMIT 10` | blocked | Access denied: unauthorized layer or source reference 'silver'. |
