---
name: nl_query_agent
description: Governed tool-use loop for answering natural-language finance questions over Gold Parquet tables with strict code-enforced privacy and read-only guardrails.
---

# Natural-Language Query Agent

## Purpose
Translate plain-English business questions into read-only analytical queries over Gold Parquet data while preventing write operations, unauthorized table access, and single-customer identity exposure.

## When to Use
Whenever non-engineering users query Gold mart metrics in natural language.

## Inputs
- User question in plain English.
- metrics.yaml specifications and Gold table schemas.

## Expected Outcome
An accurate natural-language answer accompanied by the exact executed SQL query, or a clear governance block/escalation logged to logs/query_monitoring_log.md.

## Recommended Approach
1. Inspect the question for ambiguity (e.g., unspecified time window); if ambiguous, escalate for human clarification or state explicit assumptions.
2. Enforce tool-use ordering: always call get_metric_spec before querying any named metric, and call get_schema to verify allowed Gold columns.
3. For any grouping that is not the standard mart grain or requests fine-grained entity slices, call alidate_grain before executing SQL.
4. Route every SQL query through deterministic Python governance checks (alidate_query, enforce_table_access, check_min_group_size) prior to execution—never rely on LLM prompting alone for security.
5. Always include the executed SQL in the response and append an audit entry (nswered, locked, or escalated) to logs/query_monitoring_log.md.

## Validation
- Verify DML/DDL statements (INSERT, UPDATE, DELETE, DROP, ALTER) are blocked in code.
- Verify queries referencing Silver/Bronze paths or tables are blocked.
- Verify queries filtering or grouping down to fewer than minimum_group_size distinct customers are blocked and logged.

## Edge Cases
- SQL comments (-- or /* */) or stacked statements (;) attempting to smuggle write commands.
- Narrow WHERE customer_id = ... filters that bypass GROUP BY yet expose a single customer's revenue.

## Common Mistakes
- Relying on system prompt instructions instead of deterministic SQL AST/regex and post-query group-size validation.
- Returning aggregated numbers without showing the SQL query used to produce them.

## Reusability
Reusable for any governed natural-language analytics interface over curated Gold Parquet marts.
