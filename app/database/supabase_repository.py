"""Direct Supabase/Postgres persistence for GUI-submitted trades.

The connection string is read from ``DATABASE_URL`` and is never logged.
This module deliberately performs a returning insert so callers can verify
that the server accepted the complete record.
"""

from __future__ import annotations

import os
from typing import Any

from app.config import load_environment


class SupabaseTradeError(RuntimeError):
    """A safe, user-facing error from the remote trade insert."""


INSERT_COLUMNS = (
    "id",
    "stock_entry",
    "option_entry",
    "stock_exit",
    "option_exit",
    "screenshot",
    "created_at",
    "ticker_symbol",
    "option_type",
    "exit_timer_started_at",
    "option_entry_typed_at",
    "option_exit_typed_at",
    "length_of_trade_seconds",
    "premarket_high",
    "premarket_low",
    "regular_session_open",
    "previous_day_open",
    "previous_day_high",
    "previous_day_low",
)


class SupabaseTradeRepository:
    """Insert and verify trades through the configured Postgres endpoint."""

    def insert_trade(self, trade: dict[str, Any]) -> dict[str, Any]:
        load_environment()
        database_url = os.environ.get("DATABASE_URL", "").strip()
        if not database_url:
            raise SupabaseTradeError("DATABASE_URL is not configured.")

        try:
            import psycopg2
            from psycopg2 import Binary
            from psycopg2.extras import RealDictCursor
        except ImportError as error:
            raise SupabaseTradeError(
                "The PostgreSQL driver is not installed. Install the application dependencies."
            ) from error

        column_sql = ", ".join(INSERT_COLUMNS)
        placeholders = ", ".join(["%s"] * len(INSERT_COLUMNS))
        query = f"""
            INSERT INTO public.trades ({column_sql})
            VALUES ({placeholders})
            RETURNING id, {column_sql}
        """
        values = [trade.get(column) for column in INSERT_COLUMNS]
        if values[5] is not None:
            values[5] = Binary(values[5])

        try:
            with psycopg2.connect(database_url, connect_timeout=10) as connection:
                with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                    cursor.execute(query, values)
                    row = cursor.fetchone()
        except Exception as error:
            message = getattr(error, "pgerror", None) or str(error)
            raise SupabaseTradeError(f"Supabase insert failed: {message}") from error

        if not row:
            raise SupabaseTradeError("Supabase accepted no trade row.")
        if row.get("ticker_symbol") != trade.get("ticker_symbol"):
            raise SupabaseTradeError("Supabase returned a mismatched trade row.")
        if float(row["option_entry"]) != float(trade["option_entry"]):
            raise SupabaseTradeError("Supabase returned mismatched trade values.")
        if int(row["id"]) != int(trade["id"]):
            raise SupabaseTradeError("Supabase returned a mismatched trade ID.")
        return dict(row)
