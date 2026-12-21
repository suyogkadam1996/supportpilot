"""Database connection helper.

WHY: Every part of the app that needs the database calls `get_connection()`, so the connection
details live in one place. `dict_row` returns rows as dictionaries ({"status": "shipped"})
instead of tuples, which is easier to read and easier to send to the LLM as JSON.
"""

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings


def get_connection() -> psycopg.Connection:
    # autocommit=True: each statement is saved immediately. Fine for our small, simple writes.
    return psycopg.connect(get_settings().database_url, row_factory=dict_row, autocommit=True)
