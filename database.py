"""Backward-compatible import shim for the SQLite schema helpers.

The canonical implementation lives in :mod:`app.database.schema`. This
module remains available because migrations and external scripts may still
import ``database`` from the project root.
"""

from app.database.schema import (
    TRADE_COLUMNS,
    ensure_trade_schema,
    initialize_database,
)

__all__ = ["TRADE_COLUMNS", "ensure_trade_schema", "initialize_database"]
