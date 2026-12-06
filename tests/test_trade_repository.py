import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.database.schema import ensure_trade_schema
from app.database.trade_repository import insert_trade, load_trade_table


class TradeRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "trades.db"
        self.connection = sqlite3.connect(self.path)
        ensure_trade_schema(self.connection)

    def tearDown(self):
        self.connection.close()
        self.directory.cleanup()

    def test_insert_and_load_preserves_trade_summary_format(self):
        timestamp = datetime(2026, 1, 2, 15, 4, tzinfo=timezone.utc).isoformat()
        insert_trade(
            self.connection,
            (100.0, 2.0, 105.0, 2.5),
            b"png",
            "AAPL",
            "CALL",
            timestamp,
            timestamp,
            timestamp,
            timestamp,
            12.5,
        )

        rows, total, pnl, win_rate = load_trade_table(self.path)

        self.assertEqual(total, 1)
        self.assertEqual(pnl, 0.5)
        self.assertEqual(win_rate, 100)
        self.assertEqual(rows[0][1:4], ("Jan 02, 2026 03:04 PM", "AAPL", "CALL"))
        self.assertEqual(rows[0][7:10], ("$2.50", "+$0.50", "+25.00%"))
        self.assertEqual(rows[0][10:], ("Attached", True))


if __name__ == "__main__":
    unittest.main()
