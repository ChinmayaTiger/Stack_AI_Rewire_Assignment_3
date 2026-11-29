"""Task 10: Tools for the NL query agent over Gold Parquet via Spark SQL."""

import yaml
from agent import governance
from src import config
from src.spark_session import get_spark

TOOL_SCHEMAS: list[dict] = [
    {
        "name": "get_metric_spec",
        "description": "Retrieve the official formula, grain, data_type, and dependencies for a metric from spec/metrics.yaml.",
        "input_schema": {
            "type": "object",
            "properties": {"metric_name": {"type": "string"}},
            "required": ["metric_name"],
        },
    },
    {
        "name": "get_schema",
        "description": "Retrieve allowed column names and types for an authorized Gold table.",
        "input_schema": {
            "type": "object",
            "properties": {"table_name": {"type": "string"}},
            "required": ["table_name"],
        },
    },
    {
        "name": "validate_grain",
        "description": "Validate whether a proposed GROUP BY column list is safe and meets non-identifiability rules.",
        "input_schema": {
            "type": "object",
            "properties": {"group_by_cols": {"type": "array", "items": {"type": "string"}}},
            "required": ["group_by_cols"],
        },
    },
    {
        "name": "run_sql",
        "description": "Execute a governed read-only Spark SQL query against gold_revenue_mart.",
        "input_schema": {
            "type": "object",
            "properties": {"sql": {"type": "string"}},
            "required": ["sql"],
        },
    },
]


def get_metric_spec(metric_name: str) -> dict:
    spec = yaml.safe_load(config.METRICS_SPEC.read_text(encoding="utf-8"))
    metrics = spec.get("metrics", {})
    if metric_name not in metrics:
        return {"error": f"Unknown metric '{metric_name}'. Available: {list(metrics.keys())}"}
    entry = dict(metrics[metric_name])
    entry["metric_name"] = metric_name
    entry["minimum_group_size"] = spec.get("non_identifiability", {}).get("minimum_group_size", 5)
    return entry


def get_schema(table_name: str) -> dict:
    if table_name not in governance.ALLOWED_TABLES:
        raise governance.GovernanceError(f"Access denied to schema of '{table_name}'.")
    return {
        "table_name": table_name,
        "columns": {
            "customer_id": "string",
            "plan_tier": "string",
            "billing_month": "string",
            "mrr": "decimal(12,2)",
            "prior_mrr": "decimal(12,2)",
            "new_mrr": "decimal(12,2)",
            "expansion_mrr": "decimal(12,2)",
            "contraction_mrr": "decimal(12,2)",
            "churned_mrr": "decimal(12,2)",
            "net_mrr_change": "decimal(12,2)",
        },
    }


def validate_grain(group_by_cols: list[str]) -> dict:
    spec = yaml.safe_load(config.METRICS_SPEC.read_text(encoding="utf-8"))
    min_size = int(spec.get("non_identifiability", {}).get("minimum_group_size", 5))
    cols = [c.strip().lower() for c in group_by_cols]
    if "customer_id" in cols:
        return {
            "valid": False,
            "reason": f"Grouping by customer_id violates minimum_group_size={min_size} (exposes single-customer MRR).",
        }
    allowed = governance.ALLOWED_COLUMNS["gold_revenue_mart"]
    unknown = [c for c in cols if c not in allowed]
    if unknown:
        return {"valid": False, "reason": f"Unknown or disallowed columns: {unknown}"}
    return {"valid": True, "minimum_group_size": min_size, "group_by_cols": cols}


def run_sql(sql: str) -> dict:
    governance.validate_query(sql)
    governance.enforce_table_access(sql)
    governance.check_min_group_size(sql)

    spark = get_spark("nl-query-agent")
    try:
        df = spark.read.parquet(str(config.GOLD_DIR))
        df.createOrReplaceTempView("gold_revenue_mart")
        res_df = spark.sql(sql)
        rows = [r.asDict(recursive=True) for r in res_df.limit(100).collect()]
        governance.check_min_group_size(sql, result_rows=rows)
        clean_rows = [{k: (float(v) if hasattr(v, "as_tuple") else v) for k, v in row.items()} for row in rows]
        return {"sql": sql, "row_count": len(clean_rows), "rows": clean_rows}
    finally:
        spark.stop()


def dispatch(tool_name: str, tool_input: dict) -> dict:
    if tool_name == "get_metric_spec":
        return get_metric_spec(tool_input["metric_name"])
    if tool_name == "get_schema":
        return get_schema(tool_input["table_name"])
    if tool_name == "validate_grain":
        return validate_grain(tool_input["group_by_cols"])
    if tool_name == "run_sql":
        return run_sql(tool_input["sql"])
    raise ValueError(f"Unknown tool: {tool_name}")
