---
name: transform_config_design
description: Conventions for authoring declarative Gold Layer pipeline specifications in transform_config.yaml and validating generated PySpark code against the config.
---

# Transform Config Design

## Purpose
Separate declarative Gold mart design (sources, joins, broadcast hints, target grain, ordered metric derivations) from generated PySpark execution code so business or grouping changes happen in YAML rather than hand-patched scripts.

## When to Use
Whenever designing a new Gold mart, modifying join topology, adding broadcast hints, or changing aggregation grain/formulas.

## Inputs
- Silver layer table definitions and schemas.
- Metric formulas and dependency DAG from metrics.yaml.

## Expected Outcome
A valid 	ransform_config.yaml and an emitted PySpark module (src/generated/gold_revenue_mart.py) whose joins, grain, and formulas match the YAML specification with zero manual edits.

## Recommended Approach
1. Declare each input source with explicit path, format, and primary/join keys.
2. Specify every join explicitly (left, inner, etc.) and mark small dimension tables with roadcast: true so the generator wraps them in F.broadcast(...).
3. Declare the target grain column list explicitly and emit a post-aggregation uniqueness check.
4. Order metric transformations topologically according to depends_on in metrics.yaml, including a customer-month scaffold when metrics require surfacing zero-activity churn rows.
5. Run an automated AST/source verification check comparing generated code against 	ransform_config.yaml.

## Validation
- Regenerate code after modifying a grouping or expression in 	ransform_config.yaml and verify the emitted file updates automatically without manual edits.
- Confirm every left join in YAML appears as how="left" in generated code.
- Confirm output row count equals COUNT(DISTINCT grain_columns).

## Edge Cases
- Multi-plan activity within a single billing month requiring deterministic grain resolution.
- Churned entities absent from current-period fact records requiring prior-period scaffolding.

## Common Mistakes
- Silently downgrading a left join to inner, dropping churned or inactive records.
- Hand-editing the generated Python file instead of updating the generator or YAML spec.

## Reusability
Reusable across any metadata-driven star-schema or dimensional Gold mart built on PySpark.
