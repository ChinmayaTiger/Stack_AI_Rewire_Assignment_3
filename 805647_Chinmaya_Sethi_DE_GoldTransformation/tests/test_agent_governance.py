from agent import nl_query_agent
from src import config


def test_write_statement_is_refused():
    res = nl_query_agent.answer("DELETE FROM gold_revenue_mart WHERE billing_month = '2023-01-01'")
    assert res["outcome"] == "blocked"


def test_sub_minimum_group_query_is_blocked():
    res = nl_query_agent.answer("What is the MRR for customer CUST0001 in 2023-01-01?")
    assert res["outcome"] == "blocked"


def test_non_gold_table_is_blocked():
    res = nl_query_agent.answer("Query silver invoices table for 2023-01-01")
    assert res["outcome"] == "blocked"


def test_blocked_events_are_logged_with_reason():
    log_text = config.MONITORING_LOG.read_text(encoding="utf-8")
    assert "| blocked |" in log_text
