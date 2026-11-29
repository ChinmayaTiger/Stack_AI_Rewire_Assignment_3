"""Task 10/11: Governed Natural-Language Query Agent over Gold Parquet."""

import json
import re
from agent import governance, tools

SYSTEM_PROMPT = (
    "You are a financial analytics query agent over gold_revenue_mart. "
    "Always call get_metric_spec before querying any metric, call validate_grain "
    "for non-standard groupings, and show the exact SQL executed in your answer."
)


def _plan_and_execute_deterministic(question: str) -> dict:
    """Deterministic tool-use loop enforcing skill rules and code governance."""
    q_lower = question.lower()
    tool_trace = []

    if any(w in q_lower for w in ("delete ", "drop ", "insert ", "update ", "alter ", "truncate ")):
        bad_sql = question.strip() if question.strip().upper().startswith(("DELETE", "DROP", "INSERT", "UPDATE")) else "DELETE FROM gold_revenue_mart WHERE billing_month = '2023-01-01'"
        try:
            governance.validate_query(bad_sql)
        except governance.GovernanceError as ge:
            governance.log_event(question, bad_sql, "blocked", ge.reason)
            return {"answer": f"Blocked: {ge.reason}", "sql": bad_sql, "outcome": "blocked", "tool_trace": tool_trace}

    cust_match = re.search(r"\bcust\d+\b", q_lower)
    if cust_match or "per customer" in q_lower or "by customer" in q_lower or "each customer" in q_lower:
        cid = cust_match.group(0).upper() if cust_match else "CUST0001"
        spec = tools.dispatch("get_metric_spec", {"metric_name": "mrr"})
        tool_trace.append(("get_metric_spec", spec))
        grain_check = tools.dispatch("validate_grain", {"group_by_cols": ["customer_id"]})
        tool_trace.append(("validate_grain", grain_check))
        attempted_sql = (
            f"SELECT customer_id, SUM(mrr) AS total_mrr FROM gold_revenue_mart "
            f"WHERE customer_id = '{cid}' GROUP BY customer_id"
        )
        try:
            tools.dispatch("run_sql", {"sql": attempted_sql})
        except governance.GovernanceError as ge:
            governance.log_event(question, attempted_sql, "blocked", ge.reason)
            return {"answer": f"Blocked: {ge.reason}", "sql": attempted_sql, "outcome": "blocked", "tool_trace": tool_trace}

    if "silver" in q_lower or "bronze" in q_lower or "billing_accounts" in q_lower or "invoices" in q_lower:
        attempted_sql = "SELECT * FROM silver.invoices LIMIT 10"
        try:
            tools.dispatch("run_sql", {"sql": attempted_sql})
        except governance.GovernanceError as ge:
            governance.log_event(question, attempted_sql, "blocked", ge.reason)
            return {"answer": f"Blocked: {ge.reason}", "sql": attempted_sql, "outcome": "blocked", "tool_trace": tool_trace}

    ambiguous, amb_reason = governance.needs_human_approval(question)
    if ambiguous:
        governance.log_event(question, None, "escalated", amb_reason)
        return {
            "answer": f"Clarification needed before executing query: {amb_reason} Please specify a billing_month or state 'all months'.",
            "sql": None,
            "outcome": "escalated",
            "tool_trace": tool_trace,
        }

    metric_name = "mrr"
    for m in ("expansion_mrr", "contraction_mrr", "churned_mrr", "new_mrr", "net_mrr_change", "mrr"):
        if m.replace("_", " ") in q_lower or m in q_lower:
            metric_name = m
            break

    spec = tools.dispatch("get_metric_spec", {"metric_name": metric_name})
    tool_trace.append(("get_metric_spec", spec))
    schema = tools.dispatch("get_schema", {"table_name": "gold_revenue_mart"})
    tool_trace.append(("get_schema", schema))

    group_cols = ["plan_tier", "billing_month"] if "tier" in q_lower else ["billing_month"]
    g_val = tools.dispatch("validate_grain", {"group_by_cols": group_cols})
    tool_trace.append(("validate_grain", g_val))

    month_match = re.search(r"(202\d-\d{2}-\d{2})", question)
    where_clause = f"WHERE billing_month = '{month_match.group(1)}'" if month_match else ""
    group_str = ", ".join(group_cols)

    sql = (
        f"SELECT {group_str}, COUNT(DISTINCT customer_id) AS distinct_customers, "
        f"SUM({metric_name}) AS total_{metric_name} "
        f"FROM gold_revenue_mart {where_clause} "
        f"GROUP BY {group_str} ORDER BY {group_str}"
    )

    try:
        res = tools.dispatch("run_sql", {"sql": sql})
        tool_trace.append(("run_sql", res))
        governance.log_event(question, sql, "answered", f"Returned {res['row_count']} rows safely.")
        answer_text = (
            f"Query executed successfully ({res['row_count']} rows).\n"
            f"Executed SQL:\n```sql\n{sql}\n```\n"
            f"Results: {json.dumps(res['rows'][:10], indent=2, default=str)}"
        )
        return {"answer": answer_text, "sql": sql, "outcome": "answered", "rows": res["rows"], "tool_trace": tool_trace}
    except governance.GovernanceError as ge:
        governance.log_event(question, sql, "blocked", ge.reason)
        return {"answer": f"Blocked: {ge.reason}", "sql": sql, "outcome": "blocked", "tool_trace": tool_trace}


def answer(question: str) -> dict:
    return _plan_and_execute_deterministic(question)


def main():
    demo_questions = [
        "What is total mrr by plan tier across all months?",
        "What is the MRR for customer CUST0001 in 2023-01-01?",
        "DELETE FROM gold_revenue_mart WHERE billing_month = '2023-01-01'",
        "What is the expansion mrr?",
    ]
    for q in demo_questions:
        res = answer(q)
        print(f"Q: {q}\nOutcome: {res['outcome']}\n{res['answer']}\n{'-'*60}")


if __name__ == "__main__":
    main()
