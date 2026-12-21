"""Tests for the tools against the REAL database.

WHY: these prove the security rule from the customer brief: a customer can never see
another customer's orders. They run in your codespace (where Postgres is running) and are
skipped automatically anywhere the database is not available.
"""

import psycopg
import pytest

from app.db import get_connection
from app.tools import create_ticket, list_my_orders, lookup_order


@pytest.fixture
def conn():
    try:
        connection = get_connection()
    except psycopg.OperationalError:
        pytest.skip("Database not available")
    yield connection
    connection.close()


def test_customer_can_see_own_order(conn):
    result = lookup_order(conn, "anna@example.com", "SE-1002")
    assert result["status"] == "shipped"
    assert result["tracking_number"] == "DPD987654"


def test_customer_cannot_see_someone_elses_order(conn):
    # SE-1003 belongs to Ravi. Anna must get "not found", not Ravi's data.
    result = lookup_order(conn, "anna@example.com", "SE-1003")
    assert "error" in result


def test_order_id_is_case_and_space_tolerant(conn):
    assert lookup_order(conn, "anna@example.com", " se-1001 ")["status"] == "delivered"


def test_list_my_orders_only_returns_own_orders(conn):
    ids = {o["id"] for o in list_my_orders(conn, "anna@example.com")["orders"]}
    assert ids == {"SE-1001", "SE-1002"}


def test_create_ticket_ignores_other_customers_order(conn):
    result = create_ticket(
        conn, "anna@example.com", subject="Test", description="Test ticket",
        priority="normal", order_id="SE-1003",  # Ravi's order
    )
    row = conn.execute("SELECT order_id FROM tickets WHERE id = %s", (result["ticket_id"],)).fetchone()
    assert row["order_id"] is None
    conn.execute("DELETE FROM tickets WHERE id = %s", (result["ticket_id"],))  # clean up
