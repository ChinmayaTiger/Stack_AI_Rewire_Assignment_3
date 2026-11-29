"""Task 2/4: Config-driven Spark code generator."""

from pathlib import Path
import yaml
from . import config


def load_specs(
    config_path: Path = config.TRANSFORM_CONFIG,
    metrics_path: Path = config.METRICS_SPEC,
) -> tuple[dict, dict]:
    cfg = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    metrics = yaml.safe_load(Path(metrics_path).read_text(encoding="utf-8"))
    for req in ("sources", "joins", "grain", "transformations"):
        if req not in cfg:
            raise ValueError(f"transform_config.yaml missing required key: {req}")
    if "metrics" not in metrics:
        raise ValueError("metrics.yaml missing required key: metrics")
    return cfg, metrics


def render_joins(cfg: dict) -> str:
    lines = []
    for j in cfg.get("joins", []):
        right_alias = j["right"]
        join_type = j["type"].lower()
        conds = " & ".join(
            [
                f"(F.col('{c.split('==')[0].strip()}') == F.col('{c.split('==')[1].strip()}'))"
                for c in j.get("on") or j.get(True, [])
            ]
        )
        right_expr = f"F.broadcast({right_alias}_df)" if j.get("broadcast", False) else f"{right_alias}_df"
        lines.append(f"    # Join: {j['name']} (type={join_type}, broadcast={j.get('broadcast', False)})")
        lines.append(f"    {right_alias}_clean = {right_expr}.drop('scd2_valid_from', 'scd2_valid_to', 'scd2_is_current', 'plan_tier')")
        lines.append(f"    joined_df = joined_df.join({right_alias}_clean, on={conds}, how=\"{join_type}\")")
        for cond in (j.get("on") or j.get(True, [])):
            right_col = cond.split("==")[1].strip().split(".")[-1]
            lines.append(f"    joined_df = joined_df.drop({right_alias}_clean['{right_col}'])")
    return "\n".join(lines)


def render_transformations(cfg: dict, metrics: dict) -> str:
    grain_cols = cfg["grain"]
    group_cols = cfg.get("pre_aggregation", {}).get("group_by", grain_cols)
    aggs = cfg.get("pre_aggregation", {}).get("aggregations", {"mrr": "CAST(SUM(amount_usd) AS DECIMAL(12,2))"})

    lines = []
    agg_exprs = ", ".join([f'F.expr("{expr}").alias("{col}")' for col, expr in aggs.items()])
    group_str = ", ".join([f'"{c}"' for c in group_cols])
    lines.append(f"    # Pre-aggregate to grain: {group_cols}")
    lines.append(f"    agg_df = joined_df.groupBy({group_str}).agg({agg_exprs})")

    if cfg.get("scaffold", {}).get("enabled", True):
        lines.append("""
    # Scaffold churned rows so prior-month active customers with zero current invoices have mrr = 0.00
    months_df = agg_df.select("billing_month").distinct().orderBy("billing_month")
    months_ordered = [r["billing_month"] for r in months_df.collect()]
    next_month_map = {months_ordered[i]: months_ordered[i + 1] for i in range(len(months_ordered) - 1)}

    if next_month_map:
        mapping_expr = F.create_map([F.lit(x) for pair in next_month_map.items() for x in pair])
        w_top_plan = Window.partitionBy("customer_id", "billing_month").orderBy(F.desc("mrr"), F.asc("plan_tier"))
        cust_month_df = (
            agg_df
            .withColumn("_rn", F.row_number().over(w_top_plan))
            .filter(F.col("_rn") == 1)
            .drop("_rn")
        )
        expected_next = (
            cust_month_df
            .withColumn("next_month", mapping_expr[F.col("billing_month")])
            .filter(F.col("next_month").isNotNull())
            .select(
                F.col("customer_id"),
                F.col("plan_tier"),
                F.col("next_month").alias("billing_month"),
            )
        )
        active_cust_months = agg_df.select("customer_id", "billing_month").distinct()
        churn_scaffold = (
            expected_next
            .join(active_cust_months, on=["customer_id", "billing_month"], how="left_anti")
            .withColumn("mrr", F.lit(0.00).cast("decimal(12,2)"))
        )
        agg_df = agg_df.unionByName(churn_scaffold)
""")

    lines.append("""
    # Compute customer-level monthly totals for accurate LAG across plan tier switches
    cust_monthly = (
        agg_df.groupBy("customer_id", "billing_month")
        .agg(F.sum("mrr").cast("decimal(12,2)").alias("_cust_mrr"))
    )
    w_cust = Window.partitionBy("customer_id").orderBy("billing_month")
    cust_monthly = (
        cust_monthly
        .withColumn("prior_mrr", F.lag("_cust_mrr", 1).over(w_cust).cast("decimal(12,2)"))
        .withColumn("is_first_billing_month", F.row_number().over(w_cust) == 1)
    )
    mart_df = agg_df.join(
        cust_monthly.select("customer_id", "billing_month", "prior_mrr", "is_first_billing_month"),
        on=["customer_id", "billing_month"],
        how="left",
    )
""")

    for t in cfg.get("transformations", []):
        name = t["name"]
        if name in ("prior_mrr", "is_first_billing_month"):
            continue
        expr = t["expression"]
        lines.append(f'    mart_df = mart_df.withColumn("{name}", F.expr("{expr}"))')

    grain_list_str = ", ".join([f'"{g}"' for g in grain_cols])
    lines.append(f"""
    output_cols = [
        {grain_list_str},
        "mrr",
        "prior_mrr",
        "new_mrr",
        "expansion_mrr",
        "contraction_mrr",
        "churned_mrr",
        "net_mrr_change",
    ]
    seen = set()
    final_cols = []
    for c in output_cols:
        if c not in seen:
            seen.add(c)
            final_cols.append(c)
    mart_df = mart_df.select(*final_cols)
    return mart_df
""")
    return "\n".join(lines)


def generate(
    output_path: Path = config.GENERATED_PIPELINE_PATH,
    config_path: Path = config.TRANSFORM_CONFIG,
    metrics_path: Path = config.METRICS_SPEC,
) -> str:
    cfg, metrics = load_specs(config_path, metrics_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    (out.parent / "__init__.py").touch(exist_ok=True)

    joins_code = render_joins(cfg)
    transforms_code = render_transformations(cfg, metrics)
    grain_repr = repr(cfg["grain"])
    partition_repr = repr(cfg.get("partition_by", ["billing_month"]))

    code = f'''"""AUTO-GENERATED FROM spec/transform_config.yaml AND spec/metrics.yaml.
DO NOT EDIT THIS FILE MANUALLY -- edit YAML specs and re-run src/generator.py.
"""

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

DECLARED_GRAIN = {grain_repr}
PARTITION_BY = {partition_repr}


def build_gold_revenue_mart(
    spark: SparkSession,
    invoices_df: DataFrame,
    billing_accounts_df: DataFrame,
    plan_catalog_df: DataFrame,
    salt_buckets: int = 1,
) -> DataFrame:
    inv_df = invoices_df.alias("inv")
    acct_df = billing_accounts_df.alias("acct")
    plan_df = plan_catalog_df.alias("plan")

    if salt_buckets > 1:
        inv_salted = inv_df.withColumn("_salt", (F.rand(seed=42) * salt_buckets).cast("int"))
        inv_pre = (
            inv_salted.groupBy("customer_id", "plan_id", "plan_tier", "billing_month", "_salt")
            .agg(F.sum("amount_usd").cast("decimal(12,2)").alias("amount_usd"))
            .drop("_salt")
        )
        joined_df = inv_pre.alias("inv")
    else:
        joined_df = inv_df

{joins_code}
{transforms_code}
'''
    out.write_text(code, encoding="utf-8")
    return str(out)


def verify_generated_matches_config(generated_path: Path, cfg: dict) -> list[str]:
    mismatches = []
    code_text = Path(generated_path).read_text(encoding="utf-8")
    if f"DECLARED_GRAIN = {repr(cfg['grain'])}" not in code_text:
        mismatches.append(f"Grain mismatch: expected {cfg['grain']}")
    for j in cfg.get("joins", []):
        expected_how = f'how="{j["type"].lower()}"'
        if expected_how not in code_text:
            mismatches.append(f"Join {j['name']} missing {expected_how}")
        if j.get("broadcast") and f"F.broadcast({j['right']}_df)" not in code_text:
            mismatches.append(f"Join {j['name']} missing broadcast hint")
    for t in cfg.get("transformations", []):
        if t["name"] not in ("prior_mrr", "is_first_billing_month"):
            if f'withColumn("{t["name"]}"' not in code_text:
                mismatches.append(f"Missing transformation column: {t['name']}")
    return mismatches


if __name__ == "__main__":
    p = generate()
    print(f"Generated pipeline written to: {p}")
