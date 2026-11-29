from decimal import Decimal
from pyspark.sql import functions as F
from src import config


def test_grain_is_unique(spark):
    df = spark.read.parquet(str(config.GOLD_DIR))
    total = df.count()
    assert total > 0
    distinct_grain = df.select("customer_id", "plan_tier", "billing_month").distinct().count()
    assert total == distinct_grain


def test_waterfall_reconciles(spark):
    df = spark.read.parquet(str(config.GOLD_DIR))
    monthly = (
        df.groupBy("billing_month")
        .agg(
            F.sum("mrr").alias("mrr"),
            F.sum("new_mrr").alias("new_mrr"),
            F.sum("expansion_mrr").alias("expansion_mrr"),
            F.sum("contraction_mrr").alias("contraction_mrr"),
            F.sum("churned_mrr").alias("churned_mrr"),
            F.sum("net_mrr_change").alias("net_mrr_change"),
        )
        .orderBy("billing_month")
        .collect()
    )
    assert len(monthly) >= 2
    for row in monthly:
        expected_net = (
            Decimal(str(row["new_mrr"]))
            + Decimal(str(row["expansion_mrr"]))
            - Decimal(str(row["contraction_mrr"]))
            - Decimal(str(row["churned_mrr"]))
        )
        assert abs(Decimal(str(row["net_mrr_change"])) - expected_net) <= Decimal("0.01")
