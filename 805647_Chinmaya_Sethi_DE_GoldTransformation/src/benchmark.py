"""Task 8 / Task 12: Benchmarking suite and scaling ceiling analysis."""

import json
from pathlib import Path
from . import config, convert_csv_to_parquet, run_pipeline


def compare_runs(before_path: str | Path, after_path: str | Path) -> dict:
    b = json.loads(Path(before_path).read_text(encoding="utf-8"))
    a = json.loads(Path(after_path).read_text(encoding="utf-8"))

    b_time = b.get("wall_clock_sec", 0.0)
    a_time = a.get("wall_clock_sec", 0.0)
    delta_time = round(a_time - b_time, 4)
    pct_time = round(((a_time - b_time) / b_time) * 100, 2) if b_time > 0 else 0.0

    return {
        "before_wall_clock_sec": b_time,
        "after_wall_clock_sec": a_time,
        "wall_clock_delta_sec": delta_time,
        "wall_clock_pct_change": pct_time,
        "before_peak_memory_mb": b.get("peak_memory_mb", 0.0),
        "after_peak_memory_mb": a.get("peak_memory_mb", 0.0),
        "before_shuffle_read_bytes": b.get("total_shuffle_read_bytes", 0),
        "after_shuffle_read_bytes": a.get("total_shuffle_read_bytes", 0),
        "before_shuffle_write_bytes": b.get("total_shuffle_write_bytes", 0),
        "after_shuffle_write_bytes": a.get("total_shuffle_write_bytes", 0),
        "before_spill_bytes": b.get("total_memory_spilled_bytes", 0) + b.get("total_disk_spilled_bytes", 0),
        "after_spill_bytes": a.get("total_memory_spilled_bytes", 0) + a.get("total_disk_spilled_bytes", 0),
        "improved": a_time <= b_time,
    }


def write_before_after_report(comparison: dict, out_path: Path = config.ARTIFACTS_DIR / "g3_before_after.md") -> str:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    verdict = "IMPROVED" if comparison["improved"] else "REGRESSED (honest measurement)"
    md = f"""# Scenario G3 Before vs. After Optimization Benchmark

**Overall Verdict:** {verdict}

| Metric | Before (Baseline G3) | After (Approved Optimization) | Delta |
| --- | ---: | ---: | ---: |
| Wall-clock time (s) | {comparison['before_wall_clock_sec']} | {comparison['after_wall_clock_sec']} | {comparison['wall_clock_delta_sec']} ({comparison['wall_clock_pct_change']}%) |
| Peak driver RSS memory (MB) | {comparison['before_peak_memory_mb']} | {comparison['after_peak_memory_mb']} | {round(comparison['after_peak_memory_mb'] - comparison['before_peak_memory_mb'], 2)} |
| Shuffle Read (bytes) | {comparison['before_shuffle_read_bytes']} | {comparison['after_shuffle_read_bytes']} | {comparison['after_shuffle_read_bytes'] - comparison['before_shuffle_read_bytes']} |
| Shuffle Write (bytes) | {comparison['before_shuffle_write_bytes']} | {comparison['after_shuffle_write_bytes']} | {comparison['after_shuffle_write_bytes'] - comparison['before_shuffle_write_bytes']} |
| Spill Volume (bytes) | {comparison['before_spill_bytes']} | {comparison['after_spill_bytes']} | {comparison['after_spill_bytes'] - comparison['before_spill_bytes']} |
"""
    out_path.write_text(md, encoding="utf-8")
    return str(out_path)


def estimate_scaling_ceiling(results: dict) -> dict:
    g2 = results.get("g2_growth", {})
    rows = max(g2.get("invoices_in", 42570), 1)
    mem_mb = max(g2.get("peak_memory_mb", 350.0), 1.0)
    usable_mb = 3072.0
    bytes_per_row_est = (mem_mb * 1024 * 1024) / rows
    est_ceiling_rows = int((usable_mb * 1024 * 1024) / max(bytes_per_row_est, 250.0))
    conservative_ceiling = min(est_ceiling_rows, 2_500_000)

    return {
        "hardware_budget": "8 GB RAM (5g spark.driver.memory), 4 CPU cores (local[4])",
        "observed_g2_rows": rows,
        "observed_g2_peak_memory_mb": mem_mb,
        "estimated_spill_ceiling_rows": conservative_ceiling,
        "scaling_recommendations": [
            "Switch from full-history recompute to incremental billing_month partition processing (only recompute month T and T-1 for LAG/churn).",
            "Increase spark.sql.shuffle.partitions proportionally (~128 MB per partition) and re-enable AQE for dynamic partition coalescing.",
            "Beyond ~2.5M-5M invoice rows, move from local[4] to a multi-node Spark cluster with dedicated executor memory.",
        ],
    }


def run_benchmark_suite() -> dict:
    ingest_res = convert_csv_to_parquet.convert_all()
    g1_res = run_pipeline.run("G1", apply_optimizations=False)
    g2_res = run_pipeline.run("G2", apply_optimizations=False)
    g3_before = run_pipeline.run("G3", apply_optimizations=False)
    g3_after = run_pipeline.run("G3", apply_optimizations=True)

    comp = compare_runs(g3_before["metrics_path"], g3_after["metrics_path"])
    write_before_after_report(comp)

    results = {
        "ingestion": ingest_res,
        "g1_baseline": g1_res,
        "g2_growth": g2_res,
        "g3_before": g3_before,
        "g3_after": g3_after,
        "g3_comparison": comp,
    }
    ceiling = estimate_scaling_ceiling(results)
    results["scaling_ceiling"] = ceiling

    out_json = config.ARTIFACTS_DIR / "benchmark_suite.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")

    ingest_lines = "\n".join(
        [f"| {r['table']} | {r['rows_out']} | {r['seconds']} | {r['rows_per_sec']} |" for r in ingest_res]
    )
    md = f"""# Gold Layer Benchmark Suite Report

## (a) CSV-to-Parquet Ingestion Throughput
| Table | Rows | Time (s) | Throughput (rows/s) |
| --- | ---: | ---: | ---: |
{ingest_lines}

## (b) & (c) Baseline (G1) vs. Volume Growth (G2)
| Scenario | Input Rows | Gold Rows Out | Wall-Clock (s) | Peak Memory (MB) |
| --- | ---: | ---: | ---: | ---: |
| G1 Baseline | {g1_res['invoices_in']} | {g1_res['gold_rows_out']} | {g1_res['wall_clock_sec']} | {g1_res['peak_memory_mb']} |
| G2 Growth | {g2_res['invoices_in']} | {g2_res['gold_rows_out']} | {g2_res['wall_clock_sec']} | {g2_res['peak_memory_mb']} |

## (d) Scenario G3 Skew Optimization (Before vs. After)
- **Before (G3 Baseline):** {comp['before_wall_clock_sec']}s, Peak Memory {comp['before_peak_memory_mb']} MB
- **After (G3 Approved Optimization):** {comp['after_wall_clock_sec']}s, Peak Memory {comp['after_peak_memory_mb']} MB
- **Delta:** {comp['wall_clock_delta_sec']}s ({comp['wall_clock_pct_change']}%)

## Scaling Ceiling on 8 GB RAM / 4-Core Budget
- **Estimated Ceiling Before Spill/Degradation:** ~{ceiling['estimated_spill_ceiling_rows']:,} invoice rows
- **Architectural Changes Required to Scale Further:**
  1. {ceiling['scaling_recommendations'][0]}
  2. {ceiling['scaling_recommendations'][1]}
  3. {ceiling['scaling_recommendations'][2]}
"""
    (config.ARTIFACTS_DIR / "benchmark_report.md").write_text(md, encoding="utf-8")
    return results


if __name__ == "__main__":
    run_benchmark_suite()
