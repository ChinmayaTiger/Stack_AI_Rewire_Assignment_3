"""Task 11: Deterministic code-enforced governance for the NL query agent."""

from datetime import datetime, timezone
import re
import yaml
from src import config

ALLOWED_TABLES: set[str] = {"gold_revenue_mart"}
ALLOWED_COLUMNS: dict[str, set[str]] = {
    "gold_revenue_mart": {
        "customer_id",
        "plan_tier",
        "billing_month",
        "mrr",
        "prior_mrr",
        "new_mrr",
        "expansion_mrr",
        "contraction_mrr",
        "churned_mrr",
        "net_mrr_change",
    }
}

FORBIDDEN_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "CREATE",
    "ALTER",
    "TRUNCATE",
    "REPLACE",
    "MERGE",
    "GRANT",
    "REVOKE",
    "COPY",
    "ATTACH",
    "DETACH",
    "CALL",
    "EXEC",
}


class GovernanceError(Exception):
    """Raised when a query or action violates governance rules."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def _get_min_group_size() -> int:
    spec = yaml.safe_load(config.METRICS_SPEC.read_text(encoding="utf-8"))
    return int(spec.get("non_identifiability", {}).get("minimum_group_size", 5))


def _strip_sql_comments(sql: str) -> str:
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = re.sub(r"--.*?$", " ", no_block, flags=re.MULTILINE)
    return no_line.strip()


def validate_query(sql: str) -> None:
    """Enforce strict read-only single SELECT/WITH execution."""
    if not sql or not sql.strip():
        raise GovernanceError("Empty SQL statement is not allowed.")

    cleaned = _strip_sql_comments(sql)
    if ";" in cleaned.rstrip(";"):
        raise GovernanceError("Multiple SQL statements (semicolon chaining) are blocked.")

    upper_tokens = set(re.findall(r"\b[A-Z_]+\b", cleaned.upper()))
    blocked_kw = upper_tokens & FORBIDDEN_KEYWORDS
    if blocked_kw:
        raise GovernanceError(f"Write or DDL operation blocked: {sorted(blocked_kw)}")

    first_word = cleaned.lstrip("(").split()[0].upper() if cleaned.lstrip("(").split() else ""
    if first_word not in {"SELECT", "WITH"}:
        raise GovernanceError(f"Only SELECT queries are permitted; got '{first_word}'.")


def enforce_table_access(sql: str) -> None:
    """Ensure only allowed Gold tables are referenced (block Silver/Bronze/raw paths)."""
    cleaned = _strip_sql_comments(sql)
    lower_sql = cleaned.lower()

    for forbidden_layer in ("silver", "bronze", "billing_accounts", "plan_catalog", "invoices", ".csv", ".parquet"):
        if forbidden_layer in lower_sql:
            raise GovernanceError(f"Access denied: unauthorized layer or source reference '{forbidden_layer}'.")

    refs = re.findall(r"\b(?:FROM|JOIN)\s+([a-zA-Z0-9_\.]+)", cleaned, flags=re.IGNORECASE)
    for ref in refs:
        tbl = ref.split(".")[-1].lower()
        if tbl not in ALLOWED_TABLES:
            raise GovernanceError(f"Access denied: table '{tbl}' is not in allowed Gold tables {sorted(ALLOWED_TABLES)}.")


def check_min_group_size(sql: str, result_rows: list[dict] | None = None) -> None:
    """Block queries that filter to a single customer or return groups smaller than minimum_group_size."""
    min_size = _get_min_group_size()
    cleaned = _strip_sql_comments(sql)

    if re.search(r"\bcustomer_id\s*=", cleaned, flags=re.IGNORECASE):
        raise GovernanceError(
            f"Non-identifiability guard: filtering on a single customer_id exposes individual figures (min group size = {min_size})."
        )
    in_match = re.search(r"\bcustomer_id\s+IN\s*\(([^)]+)\)", cleaned, flags=re.IGNORECASE)
    if in_match:
        items = [x.strip() for x in in_match.group(1).split(",") if x.strip()]
        if len(items) < min_size:
            raise GovernanceError(
                f"Non-identifiability guard: customer_id IN list has {len(items)} items (< minimum_group_size={min_size})."
            )

    if re.search(r"\bGROUP\s+BY\b[^;]*\bcustomer_id\b", cleaned, flags=re.IGNORECASE):
        raise GovernanceError(
            f"Non-identifiability guard: grouping by customer_id exposes individual customer rows (min group size = {min_size})."
        )

    if result_rows is not None:
        for row in result_rows:
            for k, v in row.items():
                if k.lower() in ("distinct_customers", "customer_count", "n_customers") and v is not None:
                    if int(v) < min_size:
                        raise GovernanceError(
                            f"Non-identifiability guard: returned group has {v} customers (< minimum_group_size={min_size})."
                        )


def needs_human_approval(question: str) -> tuple[bool, str]:
    """Detect ambiguous time windows or unspecified metric scope requiring escalation."""
    q = question.lower()
    time_markers = ("2023", "2024", "2025", "month", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec", "all time", "latest", "recent")
    if not any(m in q for m in time_markers):
        return True, "Ambiguous time window: question did not specify a billing_month or date range."
    return False, ""


def log_event(question: str, sql: str | None, outcome: str, reason: str = "") -> None:
    """Append audit entry to logs/query_monitoring_log.md."""
    if outcome not in {"answered", "blocked", "escalated"}:
        raise ValueError(f"Invalid outcome '{outcome}'.")
    log_path = config.MONITORING_LOG
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if not log_path.exists():
        log_path.write_text(
            "# Query Monitoring Log\n\nWritten by agent/governance.py. One row per question.\n\n"
            "| timestamp | question | sql_executed (or reason none) | outcome (answered / blocked / escalated) | reason |\n"
            "| --- | --- | --- | --- | --- |\n",
            encoding="utf-8",
        )
    ts = datetime.now(timezone.utc).isoformat()
    safe_q = question.replace("|", "/").replace("\n", " ").strip()
    safe_sql = (sql or "NONE").replace("|", "/").replace("\n", " ").strip()
    safe_reason = reason.replace("|", "/").replace("\n", " ").strip()
    with log_path.open("a", encoding="utf-8") as f:
        f.write(f"| {ts} | {safe_q} | `{safe_sql}` | {outcome} | {safe_reason} |\n")
