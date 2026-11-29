"""Shared paths and constants."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SILVER_DIR = ROOT / "data" / "silver"
GOLD_DIR = ROOT / "data" / "gold" / "revenue_mart"
TRANSFORM_CONFIG = ROOT / "spec" / "transform_config.yaml"
METRICS_SPEC = ROOT / "spec" / "metrics.yaml"
SPARK_SKILL = ROOT / ".claude" / "skills" / "spark_conventions" / "SKILL.md"
RUNTIME_METRICS_DIR = ROOT / "logs" / "runtime_metrics"
AI_INTERACTION_LOG = ROOT / "logs" / "ai_interaction_log.md"
MONITORING_LOG = ROOT / "logs" / "query_monitoring_log.md"
ARTIFACTS_DIR = ROOT / "outputs" / "artifacts"
GENERATED_PIPELINE_PATH = ROOT / "src" / "generated" / "gold_revenue_mart.py"

SCENARIOS = ["G1", "G2", "G3", "G4"]

SCENARIO_INVOICE_FILES = {
    "G1": SILVER_DIR / "invoices.parquet",
    "G2": SILVER_DIR / "invoices_growth_g2.parquet",
    "G3": SILVER_DIR / "invoices_skew_g3.parquet",
    "G4": SILVER_DIR / "invoices.parquet",
}
