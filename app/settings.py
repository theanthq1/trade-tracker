"""Application paths and runtime settings."""

from __future__ import annotations

import os
from pathlib import Path

from platformdirs import user_data_dir

from app.config import load_environment

load_environment()

PROJECT_DIR = Path(__file__).resolve().parents[1]
_configured_data_dir = os.environ.get("TRADE_TRACKER_DATA_DIR", "").strip()
if _configured_data_dir:
    DATA_DIR = Path(_configured_data_dir).expanduser()
elif os.name == "nt":
    DATA_DIR = Path(user_data_dir("Trade Tracker", "Trade Tracker"))
else:
    # Preserve the existing Linux/macOS data location and database format.
    DATA_DIR = PROJECT_DIR

DATABASE_PATH = DATA_DIR / "trades.db"


def app_data_dir() -> Path:
    """Return the platform-appropriate directory containing app data."""
    return DATA_DIR


def database_path() -> Path:
    return DATABASE_PATH


def prepare_database_path() -> Path:
    """Return the database path, creating its parent directory if needed."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    return DATABASE_PATH


def diagnostic_summary() -> str:
    return f"Database: {database_path()}"
