"""Task 1: CSV -> Parquet ingestion with explicit schema, Snappy compression, and partitioning."""

import time
from pathlib import Path
from pyspark.sql import SparkSession
from pyspark.sql.types import (
    BooleanType,
    DateType,
    DecimalType,
    StringType,
    StructField,
    StructType,
)
from . import config
from .spark_session import get_spark

SCHEMAS = {
    "billing_accounts": StructType([
        StructField("customer_id", StringType(), False),
        StructField("account_name", StringType(), True),
        StructField("email_masked", StringType(), True),
        StructField("signup_date", DateType(), True),
        StructField("country", StringType(), True),
        StructField("scd2_valid_from", DateType(), True),
        StructField("scd2_valid_to", DateType(), True),
        StructField("scd2_is_current", BooleanType(), True),
    ]),
    "plan_catalog": StructType([
        StructField("plan_id", StringType(), False),
        StructField("plan_tier", StringType(), False),
        StructField("monthly_price_usd", DecimalType(12, 2), True),
        StructField("is_active", BooleanType(), True),
        StructField("scd2_valid_from", DateType(), True),
        StructField("scd2_valid_to", DateType(), True),
        StructField("scd2_is_current", BooleanType(), True),
    ]),
    "invoices": StructType([
        StructField("invoice_id", StringType(), False),
        StructField("customer_id", StringType(), False),
        StructField("plan_id", StringType(), False),
        StructField("plan_tier", StringType(), False),
        StructField("billing_month", StringType(), False),
        StructField("amount_usd", DecimalType(12, 2), False),
        StructField("scd2_valid_from", DateType(), True),
        StructField("scd2_valid_to", DateType(), True),
        StructField("scd2_is_current", BooleanType(), True),
    ]),
}


def get_schema(table_name: str) -> StructType:
    key = "invoices" if table_name.startswith("invoices") else table_name
    if key not in SCHEMAS:
        raise ValueError(f"Unknown Silver table: {table_name}")
    return SCHEMAS[key]


def convert_csv_to_parquet(
    spark: SparkSession,
    table_name: str,
    csv_path: Path,
    out_path: Path,
    partition_cols: list[str] | None = None,
) -> dict:
    schema = get_schema(table_name)
    t0 = time.perf_counter()
    df = (
        spark.read
        .option("header", "true")
        .option("mode", "FAILFAST")
        .schema(schema)
        .csv(str(csv_path))
    )
    rows_in = df.count()
    writer = df.write.mode("overwrite").option("compression", "snappy")
    if partition_cols:
        writer = writer.partitionBy(*partition_cols)
    writer.parquet(str(out_path))
    elapsed = max(time.perf_counter() - t0, 1e-6)

    df_out = spark.read.parquet(str(out_path))
    rows_out = df_out.count()
    assert rows_in == rows_out, f"Row count mismatch for {table_name}: {rows_in} != {rows_out}"

    return {
        "table": table_name,
        "rows_in": rows_in,
        "rows_out": rows_out,
        "seconds": round(elapsed, 4),
        "rows_per_sec": round(rows_out / elapsed, 2),
        "partitioned_by": partition_cols or [],
        "output_path": str(out_path),
    }


def verify_conversion(spark: SparkSession, csv_path: Path, parquet_path: Path, table_name: str) -> bool:
    schema = get_schema(table_name)
    src_df = spark.read.option("header", "true").schema(schema).csv(str(csv_path))
    dst_df = spark.read.parquet(str(parquet_path))
    if src_df.count() != dst_df.count():
        return False
    return set(src_df.columns) == set(dst_df.columns)


def convert_all(spark: SparkSession | None = None) -> list[dict]:
    own_spark = spark is None
    if own_spark:
        spark = get_spark("csv-to-parquet-ingestion")
    results = []
    try:
        tables = [
            ("billing_accounts", config.SILVER_DIR / "billing_accounts.csv", config.SILVER_DIR / "billing_accounts.parquet", None),
            ("plan_catalog", config.SILVER_DIR / "plan_catalog.csv", config.SILVER_DIR / "plan_catalog.parquet", None),
            ("invoices", config.SILVER_DIR / "invoices.csv", config.SILVER_DIR / "invoices.parquet", ["billing_month"]),
            ("invoices_growth_g2", config.SILVER_DIR / "invoices_growth_g2.csv", config.SILVER_DIR / "invoices_growth_g2.parquet", ["billing_month"]),
            ("invoices_skew_g3", config.SILVER_DIR / "invoices_skew_g3.csv", config.SILVER_DIR / "invoices_skew_g3.parquet", ["billing_month"]),
        ]
        for name, csv_p, pq_p, parts in tables:
            if csv_p.exists():
                res = convert_csv_to_parquet(spark, name, csv_p, pq_p, parts)
                results.append(res)
                print(f"[INGEST] {name}: {res['rows_out']} rows -> {pq_p.name} ({res['rows_per_sec']} rows/s)")
    finally:
        if own_spark:
            spark.stop()
    return results


if __name__ == "__main__":
    convert_all()
