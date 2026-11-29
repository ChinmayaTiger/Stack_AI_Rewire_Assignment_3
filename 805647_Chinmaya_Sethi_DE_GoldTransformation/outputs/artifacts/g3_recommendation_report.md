# Scenario G3 AI Optimization Recommendation Report

## 1. [OPT-1] Two-Stage Salted Pre-Aggregation on Skewed customer_id
- **Proposed Change:** Add 4-bucket random salt (_salt) to invoices before initial groupBy(customer_id, plan_id, plan_tier, billing_month, _salt), then aggregate final grain.
- **Cited Metric:** `partition_row_skew: max_rows=3000 vs median_rows=12.0 (skew_ratio=250.0x > 3.0 threshold)`
- **Evidence Validation:** PASS — Verified against skew finding (partition_row_skew: ratio=250.0).
- **Expected Impact:** Splits the single hot customer partition across 4 worker threads, eliminating single-task straggler bottleneck.
- **Risk / Trade-off:** Introduces an extra pre-aggregation step; outputs remain mathematically identical (SUM is associative).

## 2. [OPT-2] Composite Key Repartitioning & Shuffle Partition Tuning (4 partitions)
- **Proposed Change:** Repartition input DataFrame across 4 partitions on (customer_id, billing_month) and align spark.sql.shuffle.partitions=4 to match local[4] cores.
- **Cited Metric:** `total_shuffle_read_bytes=144365 across 8 partitions on 4 CPU cores`
- **Evidence Validation:** PASS — Verified against collected runtime metric 'total_shuffle_read_bytes'.
- **Expected Impact:** Eliminates second-wave task scheduling overhead on a 4-core machine.
- **Risk / Trade-off:** Adds one upfront repartition exchange; neutral or slight overhead if data is already small.

## 3. [OPT-3] Increase spark.driver.memory to Mitigate Disk Spill
- **Proposed Change:** Increase spark.driver.memory from 5g to 6g to prevent sort-merge disk spill.
- **Cited Metric:** `total_disk_spilled_bytes=0`
- **Evidence Validation:** FAIL — REJECTED CLAIM: Recommendation cites disk/memory spill, but observed spill bytes == 0.
- **Expected Impact:** Eliminates disk spill during wide shuffles.
- **Risk / Trade-off:** Violates the 8 GB RAM / 5g driver cap guardrail and has zero observed spill to justify it.
