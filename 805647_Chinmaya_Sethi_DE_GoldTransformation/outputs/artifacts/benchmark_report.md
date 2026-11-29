# Gold Layer Benchmark Suite Report

## (a) CSV-to-Parquet Ingestion Throughput
| Table | Rows | Time (s) | Throughput (rows/s) |
| --- | ---: | ---: | ---: |
| billing_accounts | 120 | 9.62 | 12.47 |
| plan_catalog | 4 | 0.67 | 6.01 |
| invoices | 474 | 1.59 | 298.25 |
| invoices_growth_g2 | 42570 | 3.05 | 13963.44 |
| invoices_skew_g3 | 3458 | 0.51 | 6742.1 |

## (b) & (c) Baseline (G1) vs. Volume Growth (G2)
| Scenario | Input Rows | Gold Rows Out | Wall-Clock (s) | Peak Memory (MB) |
| --- | ---: | ---: | ---: | ---: |
| G1 Baseline | 474 | 480 | 15.4286 | 63.87 |
| G2 Growth | 42570 | 4853 | 24.9162 | 67.07 |

## (d) Scenario G3 Skew Optimization (Before vs. After)
- **Before (G3 Baseline):** 9.1359s, Peak Memory 66.45 MB
- **After (G3 Approved Optimization):** 5.6675s, Peak Memory 66.47 MB
- **Delta:** -3.4684s (-37.96%)

## Scaling Ceiling on 8 GB RAM / 4-Core Budget
- **Estimated Ceiling Before Spill/Degradation:** ~1,949,829 invoice rows
- **Architectural Changes Required to Scale Further:**
  1. Switch from full-history recompute to incremental billing_month partition processing (only recompute month T and T-1 for LAG/churn).
  2. Increase spark.sql.shuffle.partitions proportionally (~128 MB per partition) and re-enable AQE for dynamic partition coalescing.
  3. Beyond ~2.5M-5M invoice rows, move from local[4] to a multi-node Spark cluster with dedicated executor memory.
