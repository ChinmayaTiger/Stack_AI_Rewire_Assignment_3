from decimal import Decimal
import yaml
from pyspark.sql import functions as F
from src import config


def test_gold_mrr_reconciles_to_silver(spark):
    spec = yaml.safe_load(config.METRICS_SPEC.read_text(encoding="utf-8"))
    tol_pct = Decimal(str(spec["data_quality_checks"]["reconciliation_to_silver"]["tolerance_pct"])) / Decimal("100")

    silver_inv = spark.read.parquet(str(config.SILVER_DIR / "invoices.parquet"))
    gold_df = spark.read.parquet(str(config.GOLD_DIR))

    s_total = Decimal(str(silver_inv.agg(F.sum("amount_usd")).collect()[0][0]))
    g_total = Decimal(str(gold_df.agg(F.sum("mrr")).collect()[0][0]))
    assert abs(g_total - s_total) <= tol_pct * s_total
