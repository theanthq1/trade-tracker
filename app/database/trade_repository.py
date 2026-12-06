"""Persistence operations for recorded trades."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Sequence


TRADE_TABLE_COLUMNS = (
    "id",
    "ticker_symbol",
    "option_type",
    "stock_entry",
    "option_entry",
    "stock_exit",
    "option_exit",
    "screenshot",
    "created_at",
    "option_entry_typed_at",
    "option_exit_typed_at",
)


def next_trade_id(connection: sqlite3.Connection) -> int:
    """Return the next stable trade ID before a remote-first insert."""
    row = connection.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM trades").fetchone()
    return int(row[0])


def load_trade_table(db_path: str | Path) -> list:
    """Load and format the trade rows and summary used by the Analyze page."""
    with sqlite3.connect(str(db_path)) as connection:
        rows = connection.execute(
            """
            SELECT id, ticker_symbol, option_type, stock_entry, option_entry,
                   stock_exit, option_exit, screenshot, created_at,
                   option_entry_typed_at, option_exit_typed_at
            FROM trades
            ORDER BY id DESC
            """
        ).fetchall()

    trades = []
    wins = 0
    total_pnl = 0.0
    closed_count = 0
    for row in rows:
        (
            trade_id,
            ticker_symbol,
            option_type,
            stock_entry,
            option_entry,
            stock_exit,
            option_exit,
            screenshot,
            created_at,
            _entry_typed_at,
            exit_typed_at,
        ) = row
        is_closed = bool(exit_typed_at and option_exit and option_exit > 0)
        pnl = option_exit - option_entry if is_closed else 0.0
        percentage = pnl / option_entry * 100 if is_closed and option_entry else 0.0
        if is_closed:
            closed_count += 1
            total_pnl += pnl
            wins += pnl > 0
        trades.append(
            (
                trade_id,
                datetime.fromisoformat(created_at).strftime("%b %d, %Y %I:%M %p"),
                ticker_symbol or "—",
                option_type or "—",
                f"${stock_entry:.2f}" if stock_entry else "—",
                f"${option_entry:.2f}" if option_entry else "—",
                f"${stock_exit:.2f}" if is_closed else "—",
                f"${option_exit:.2f}" if is_closed else "—",
                f"{'+' if pnl >= 0 else '-'}${abs(pnl):.2f}" if is_closed else "—",
                f"{'+' if percentage >= 0 else '-'}{abs(percentage):.2f}%" if is_closed else "—",
                "Attached" if screenshot else "—",
                is_closed and pnl >= 0,
            )
        )
    return [
        trades,
        closed_count,
        total_pnl,
        round(wins / closed_count * 100) if closed_count else 0,
    ]


def insert_trade(
    connection: sqlite3.Connection,
    values: Sequence[float],
    image_bytes: bytes,
    ticker_symbol: str,
    option_type: str,
    created_at: str,
    exit_timer_started_at: str | None,
    option_entry_typed_at: str | None,
    option_exit_typed_at: str | None,
    length_of_trade_seconds: float | None,
    trade_id: int | None = None,
) -> None:
    """Insert one recorded trade and commit it."""
    columns = "id, " if trade_id is not None else ""
    columns += "stock_entry, option_entry, stock_exit, option_exit, screenshot, created_at, ticker_symbol, option_type, exit_timer_started_at, option_entry_typed_at, option_exit_typed_at, length_of_trade_seconds, premarket_high, premarket_low, previous_day_high, previous_day_low"
    placeholders = "?, " if trade_id is not None else ""
    placeholders += "?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL"
    parameters = ((trade_id,) if trade_id is not None else ()) + (
        *values,
        image_bytes,
        created_at,
        ticker_symbol,
        option_type,
        exit_timer_started_at,
        option_entry_typed_at,
        option_exit_typed_at,
        length_of_trade_seconds,
    )
    connection.execute(f"INSERT INTO trades ({columns}) VALUES ({placeholders})", parameters)
    connection.commit()
