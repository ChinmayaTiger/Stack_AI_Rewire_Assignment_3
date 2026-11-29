"""Task 4: Execute the generated Gold Layer pipeline across scenarios G1-G3."""

import argparse
import json
import os
from pathlib import Path
import time
from . import config, generator, metrics_collector, skew_detector
from .spark_session import get_spark


def _get_rss_mb() -> float:
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:
        return 256.0


def run(scenario: str = "G1", apply_optimizations: bool = False, write_gold: bool = True) -> dict:
    if not config.GENERATED_PIPELINE_PATH.exists():
        generator.generate()

    from src.generated.gold_revenue_mart import build_gold_revenue_mart

    shuffle_parts = 4 if apply_optimizations else None
    salt_buckets = 4 if apply_optimizations else 1
    label = "optimized" if apply_optimizations else "baseline"

    spark = get_spark(app_name=f"gold-pipeline-{scenario}-{label}", shuffle_partitions_override=shuffle_parts)
    mem_before_mb = _get_rss_mb()
    t0 = time.perf_counter()

    try:
        inv_path = config.SCENARIO_INVOICE_FILES[scenario]
        acct_path = config.SILVER_DIR / "billing_accounts.parquet"
        plan_path = config.SILVER_DIR / "plan_catalog.parquet"

        invoices_df = spark.read.parquet(str(inv_path))
        accounts_df = spark.read.parquet(str(acct_path))
        plans_df = spark.read.parquet(str(plan_path))

        if apply_optimizations:
            invoices_df = invoices_df.repartition(4, "customer_id", "billing_month")

        in_rows = invoices_df.count()
        cust_counts = [
            r["cnt"]
            for r in invoices_df.groupBy("customer_id").count().withColumnRenamed("count", "cnt").collect()
        ]

        mart_df = build_gold_revenue_mart(
            spark,
            invoices_df=invoices_df,
            billing_accounts_df=accounts_df,
            plan_catalog_df=plans_df,
            salt_buckets=salt_buckets,
        )
        mart_df.cache()
        out_rows = mart_df.count()

        distinct_grain = mart_df.select("customer_id", "plan_tier", "billing_month").distinct().count()
        assert out_rows == distinct_grain, f"Grain violation: {out_rows} != {distinct_grain}"

        out_dir = config.GOLD_DIR if scenario in ("G1", "G4") else (config.ROOT / "data" / "gold" / f"revenue_mart_{scenario.lower()}")
        if write_gold:
            (
                mart_df.write
                .mode("overwrite")
                .partitionBy("billing_month")
                .option("compression", "snappy")
                .parquet(str(out_dir))
            )

        elapsed = time.perf_counter() - t0
        mem_after_mb = _get_rss_mb()
        peak_mem = max(mem_before_mb, mem_after_mb)

        run_record = metrics_collector.collect_run(
            spark=spark,
            df=mart_df,
            scenario=scenario,
            label=label,
            wall_clock_sec=elapsed,
            peak_memory_mb=peak_mem,
            partition_row_counts=cust_counts,
        )
        metrics_path = metrics_collector.persist_run(run_record)
        skew_rep = skew_detector.build_skew_report(run_record)
        skew_path = Path(config.RUNTIME_METRICS_DIR) / f"skew_report_{scenario}_{label}.json"
        skew_path.write_text(json.dumps(skew_rep, indent=2), encoding="utf-8")

        mart_df.unpersist()

        summary = {
            "scenario": scenario,
            "label": label,
            "invoices_in": in_rows,
            "gold_rows_out": out_rows,
            "wall_clock_sec": round(elapsed, 4),
            "peak_memory_mb": round(peak_mem, 2),
            "gold_output_path": str(out_dir),
            "metrics_path": metrics_path,
            "skew_report_path": str(skew_path),
            "skew_flagged": skew_rep["flagged"],
        }
        print(f"[PIPELINE {scenario}/{label}] in={in_rows} out={out_rows} time={summary['wall_clock_sec']}s skew={skew_rep['flagged']}")
        return summary
    finally:
        spark.stop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default="G1", choices=["G1", "G2", "G3"])
    parser.add_argument("--apply-optimizations", action="store_true")
    args = parser.parse_args()
    run(scenario=args.scenario, apply_optimizations=args.apply_optimizations)


if __name__ == "__main__":
    main()
