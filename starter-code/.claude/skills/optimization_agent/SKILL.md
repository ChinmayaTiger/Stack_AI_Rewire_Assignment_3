---
name: optimization_agent
description: Governance and structure rules for an AI optimization agent that diagnoses Spark execution plans, runtime metrics, and skew reports without auto-applying changes.
---

# Optimization Agent

## Purpose
Analyze Spark physical plans, stage/task runtime metrics, and programmatic skew reports to produce ranked, evidence-backed optimization proposals subject to strict human approval.

## When to Use
When a pipeline run exhibits task duration skew, memory/disk spill, or excessive shuffle overhead on a constrained hardware budget.

## Inputs
- Formatted Spark execution plan (df.explain(mode="formatted")).
- Structured stage/task runtime metrics JSON (durations, shuffle read/write, spill bytes).
- Programmatic skew detector report JSON.

## Expected Outcome
A structured, ranked list of 2 to 4 candidate optimizations, each citing exact observed metric values, expected impact, and trade-offs, followed by an explicit human approval/rejection log before any code or config changes.

## Recommended Approach
1. Parse runtime metrics and skew findings first; reject any hypothesis not backed by an observed stage metric or plan operator.
2. Rank 2 to 4 concrete optimizations (e.g., key salting for skewed joins/aggregations, explicit repartitioning, shuffle partition tuning, broadcast join enforcement).
3. Require every recommendation object to carry id, 	itle, proposed_change, cited_metric, 
ationale, expected_impact, and 
isk_tradeoff.
4. Validate cited metrics programmatically against the collected metrics JSON before presenting to the human reviewer.
5. Never mutate pipeline code or config directly; write recommendations to an artifact and wait for explicit human approval (pproved or 
ejected + one-line reason).

## Validation
- Verify every recommendation cites a real metric key and value present in the collected run JSON.
- Confirm the agent module has zero write paths to src/ or spec/.
- Verify at least one recommendation is independently verified against raw stage metrics before approval.

## Edge Cases
- Clean baseline runs with zero skew flags should yield low-priority or no-op tuning notes rather than fabricated bottlenecks.
- Salting a skewed key can introduce extra aggregation stages that slightly increase wall-clock time on small datasets; benchmark honestly.

## Common Mistakes
- Allowing the agent to auto-apply config patches without human sign-off.
- Accepting a recommendation whose cited metric does not match the actual stage telemetry.

## Reusability
Applicable to any PySpark batch optimization workflow requiring auditable human-in-the-loop review.
