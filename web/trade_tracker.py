#!/usr/bin/env python3
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget
)

try:
    from ib_async import IB, Option, Stock
except ImportError:
    IB = Option = Stock = None

APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "trades.db"

# TWS paper-trading is normally 7497; live TWS is normally 7496.
# Your existing setup has been using 7496, so keep that as the default here.
TWS_HOST = "127.0.0.1"
TWS_PORT = 7496
TWS_CLIENT_ID = 22


class TradeTracker(QMainWindow):
    def __init__(self):
        super().__init__()
        self.image_bytes = None
        self.price_typed_at = {
            "option_entry": None,
            "option_exit": None,
        }
        self.db = sqlite3.connect(DB_PATH)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                stock_entry REAL NOT NULL,
                option_entry REAL NOT NULL,
                stock_exit REAL NOT NULL,
                option_exit REAL NOT NULL,
                screenshot BLOB,
                created_at TEXT NOT NULL
            )
        """)
        self.db.commit()
        self.ensure_trade_columns()
        self.setWindowTitle("Trade Tracker")
        self.resize(1320, 760)
        self.build_ui()
        self.load_trades()
        QShortcut(QKeySequence.Paste, self, activated=self.paste_image)

    def build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(28, 24, 28, 28)
        outer.setSpacing(22)

        heading = QHBoxLayout()
        title = QLabel("Trade tracker")
        title.setObjectName("title")
        heading.addWidget(title)
        heading.addStretch()
        local = QLabel("●  LOCAL ONLY")
        local.setObjectName("localBadge")
        heading.addWidget(local)
        outer.addLayout(heading)

        stats = QHBoxLayout()
        self.total_stat = self.stat_card("TOTAL TRADES", "0")
        self.pnl_stat = self.stat_card("OPTION P/L", "$0.00")
        self.win_stat = self.stat_card("WIN RATE", "0%")
        for card in (self.total_stat[0], self.pnl_stat[0], self.win_stat[0]):
            stats.addWidget(card)
        outer.addLayout(stats)

        body = QHBoxLayout()
        body.setSpacing(22)
        form_card = QFrame()
        form_card.setObjectName("card")
        form_card.setFixedWidth(370)
        form_layout = QVBoxLayout(form_card)
        form_layout.setContentsMargins(22, 22, 22, 22)
        form_layout.setSpacing(10)
        form_title = QLabel("NEW TRADE")
        form_title.setObjectName("eyebrow")
        form_layout.addWidget(form_title)

        ticker_label = QLabel("Ticker")
        ticker_label.setObjectName("fieldLabel")
        self.ticker_input = QLineEdit()
        self.ticker_input.setPlaceholderText("e.g. MU, SPY, NVDA")
        self.ticker_input.setMaxLength(12)
        self.ticker_input.setMinimumHeight(38)
        form_layout.addWidget(ticker_label)
        form_layout.addWidget(self.ticker_input)

        strike_label = QLabel("Strike")
        strike_label.setObjectName("fieldLabel")
        self.strike_input = QDoubleSpinBox()
        self.strike_input.setPrefix("$ ")
        self.strike_input.setDecimals(2)
        self.strike_input.setMinimum(0.00)
        self.strike_input.setMaximum(1_000_000.00)
        self.strike_input.setSingleStep(0.50)
        self.strike_input.setAlignment(Qt.AlignRight)
        self.strike_input.setMinimumHeight(38)
        form_layout.addWidget(strike_label)
        form_layout.addWidget(self.strike_input)

        type_label = QLabel("Option type")
        type_label.setObjectName("fieldLabel")
        self.option_type_input = QComboBox()
        self.option_type_input.addItem("Call", "C")
        self.option_type_input.addItem("Put", "P")
        self.option_type_input.setMinimumHeight(38)
        form_layout.addWidget(type_label)
        form_layout.addWidget(self.option_type_input)

        nearest_note = QLabel("Expiration: automatically uses the soonest valid expiration")
        nearest_note.setObjectName("helperText")
        nearest_note.setWordWrap(True)
        form_layout.addWidget(nearest_note)

        self.inputs = {}
        fields = [
            ("stock_entry", "Stock price at entry"),
            ("option_entry", "Option price at entry"),
            ("stock_exit", "Stock exit price"),
            ("option_exit", "Option price at exit"),
        ]
        for key, label_text in fields:
            label = QLabel(label_text)
            label.setObjectName("fieldLabel")
            field = QDoubleSpinBox()
            field.setPrefix("$ ")
            field.setDecimals(2)
            field.setMinimum(0.00)
            field.setMaximum(1_000_000.00)
            field.setSingleStep(0.01)
            field.setValue(0.00)
            field.setAlignment(Qt.AlignRight)
            field.setMinimumHeight(38)
            self.inputs[key] = field
            if key in self.price_typed_at:
                field.valueChanged.connect(
                    lambda value, field_key=key: self.capture_price_time(field_key, value)
                )
            form_layout.addWidget(label)
            form_layout.addWidget(field)

        contracts = QLabel("Contracts: 1 (fixed)")
        contracts.setObjectName("fieldLabel")
        form_layout.addWidget(contracts)

        self.image_preview = QLabel("Paste a PNG screenshot\nCtrl + V")
        self.image_preview.setObjectName("imageDrop")
        self.image_preview.setAlignment(Qt.AlignCenter)
        self.image_preview.setMinimumHeight(100)
        self.image_preview.setScaledContents(False)
        form_layout.addWidget(self.image_preview)

        actions = QHBoxLayout()
        paste = QPushButton("Paste image")
        paste.clicked.connect(self.paste_image)
        clear = QPushButton("Clear image")
        clear.setObjectName("secondaryButton")
        clear.clicked.connect(self.clear_image)
        actions.addWidget(paste)
        actions.addWidget(clear)
        form_layout.addLayout(actions)

        add = QPushButton("Add entry")
        add.setObjectName("primaryButton")
        add.setMinimumHeight(44)
        add.clicked.connect(self.add_trade)
        form_layout.addWidget(add)
        body.addWidget(form_card)

        table_card = QFrame()
        table_card.setObjectName("card")
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_heading = QLabel("Trade history")
        table_heading.setObjectName("tableTitle")
        table_heading.setContentsMargins(20, 18, 20, 6)
        table_layout.addWidget(table_heading)
        self.table = QTableWidget(0, 11)
        self.table.setShowGrid(True)
        self.table.setHorizontalHeaderLabels([
            "Date", "Ticker", "Type", "Strike", "Expiration", "DTE",
            "Stock entry", "Option entry", "Stock exit", "Option exit", "Option P/L"
        ])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)
        table_layout.addWidget(self.table)
        body.addWidget(table_card, 1)
        outer.addLayout(body, 1)

        self.setStyleSheet("""
            #root { background: #d4d0c8; color: #000000; }
            QWidget { font-family: "Tahoma", "Arial", sans-serif; font-size: 13px; color: #000000; }

            #title { color: #000080; font-size: 22px; font-weight: bold; }
            #localBadge { color: #006000; font-size: 11px; font-weight: bold; }
            #statLabel, #eyebrow, #fieldLabel { color: #000000; font-weight: bold; }
            #helperText { color: #404040; font-size: 11px; }
            #statValue, #tableTitle { color: #000080; font-size: 18px; font-weight: bold; }

            #card { background: #ece9d8; border: 2px outset #ffffff; border-radius: 0; }

            QDoubleSpinBox, QLineEdit, QComboBox {
                background: #ffffff; color: #000000; border: 2px inset #d4d0c8;
                border-radius: 0; padding: 4px; font-size: 15px;
            }
            QDoubleSpinBox:focus, QLineEdit:focus, QComboBox:focus { border: 2px inset #000080; }

            #imageDrop { background: #ffffff; color: #404040; border: 2px inset #d4d0c8; border-radius: 0; }

            QPushButton { background: #d4d0c8; color: #000000; border: 2px outset #ffffff; border-radius: 0; padding: 6px 12px; font-weight: normal; }
            QPushButton:hover { background: #e5e5e5; }
            QPushButton:pressed { border: 2px inset #ffffff; }
            #primaryButton { background: #d4d0c8; color: #000000; font-weight: bold; }
            #secondaryButton { color: #000000; }

            QTableWidget { background: #ffffff; alternate-background-color: #f2f2f2; color: #000000; border: 2px inset #d4d0c8; gridline-color: #808080; selection-background-color: #000080; selection-color: #ffffff; }
            QTableWidget::item { border-right: 1px solid #808080; border-bottom: 1px solid #808080; padding: 5px; }
            QHeaderView::section { background: #d4d0c8; color: #000000; border: none; border-right: 1px solid #808080; border-bottom: 1px solid #808080; padding: 6px; font-weight: bold; }
        """)

    def stat_card(self, label_text, value_text):
        frame = QFrame()
        frame.setObjectName("card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 14, 18, 14)
        label = QLabel(label_text)
        label.setObjectName("statLabel")
        value = QLabel(value_text)
        value.setObjectName("statValue")
        layout.addWidget(label)
        layout.addWidget(value)
        return frame, value

    def ensure_trade_columns(self):
        existing_columns = {
            row[1] for row in self.db.execute("PRAGMA table_info(trades)")
        }
        columns_to_add = {
            "option_entry_typed_at": "TEXT",
            "option_exit_typed_at": "TEXT",
            "length_of_trade_seconds": "REAL",
            "ticker_symbol": "TEXT",
            "strike": "REAL",
            "option_type": "TEXT",
            "dte": "INTEGER",
            "expiration_date": "TEXT",
            "option_conid": "INTEGER",
            "option_local_symbol": "TEXT",
            "contracts": "INTEGER NOT NULL DEFAULT 1",
        }
        for column_name, column_type in columns_to_add.items():
            if column_name not in existing_columns:
                self.db.execute(
                    f"ALTER TABLE trades ADD COLUMN {column_name} {column_type}"
                )
        self.db.commit()

    def capture_price_time(self, field_key, value):
        if value <= 0:
            self.price_typed_at[field_key] = None
        elif self.price_typed_at[field_key] is None:
            self.price_typed_at[field_key] = datetime.now().astimezone()

    def resolve_nearest_option(self, ticker, strike, right, entry_typed_at):
        if IB is None:
            raise RuntimeError(
                "ib_async is not installed. Install it with: pip install ib_async"
            )

        ib = IB()
        try:
            ib.connect(TWS_HOST, TWS_PORT, clientId=TWS_CLIENT_ID, timeout=5)

            stock = Stock(ticker, "SMART", "USD")
            qualified_stocks = ib.qualifyContracts(stock)
            stock = next((c for c in qualified_stocks if c is not None), None)
            if stock is None:
                raise RuntimeError(f"IBKR could not resolve the underlying {ticker}.")

            chains = ib.reqSecDefOptParams(
                stock.symbol,
                "",
                stock.secType,
                stock.conId,
            )
            if not chains:
                raise RuntimeError(f"IBKR returned no option chains for {ticker}.")

            entry_day = entry_typed_at.date()
            entry_day_string = entry_day.strftime("%Y%m%d")
            expirations = sorted({
                exp
                for chain in chains
                for exp in chain.expirations
                if exp >= entry_day_string
            })
            if not expirations:
                raise RuntimeError(f"No current or future option expirations found for {ticker}.")

            # Start with the soonest expiration, but only accept it if the exact
            # strike actually exists for that expiration. reqSecDefOptParams
            # exposes unioned strikes, so reqOptionStrikes is used for the
            # expiration-specific validation.
            chosen = None
            nearest_for_message = []
            for expiration in expirations:
                strike_groups = ib.reqOptionStrikes(stock, expiration)
                matching_groups = []
                for group in strike_groups:
                    if group.expiration != expiration:
                        continue
                    group_strikes = [float(s) for s in group.strikes]
                    nearest_for_message.extend(group_strikes)
                    if any(abs(s - strike) < 0.001 for s in group_strikes):
                        matching_groups.append(group)

                if not matching_groups:
                    # The rule is the earliest expiration that lists the exact
                    # strike, not the earliest expiration regardless of strike.
                    continue

                # Prefer the most standard 100-share multiplier when available.
                matching_groups.sort(
                    key=lambda g: (str(g.multiplier) != "100", str(g.tradingClass))
                )
                group = matching_groups[0]

                option = Option(
                    ticker,
                    expiration,
                    strike,
                    right,
                    "SMART",
                    multiplier=str(group.multiplier or "100"),
                    currency="USD",
                    tradingClass=group.tradingClass,
                )
                qualified_options = ib.qualifyContracts(option)
                option = next((c for c in qualified_options if c is not None), None)
                if option is not None:
                    chosen = (expiration, option)
                    break

            if chosen is None:
                unique_strikes = sorted(set(nearest_for_message), key=lambda s: abs(s - strike))
                nearest_text = ", ".join(f"{s:g}" for s in unique_strikes[:6])
                detail = f" Nearest strikes returned: {nearest_text}." if nearest_text else ""
                raise RuntimeError(
                    f"IBKR could not find strike {strike:g} in the nearest available expirations for {ticker}." + detail
                )

            expiration, option = chosen
            expiration_day = datetime.strptime(expiration, "%Y%m%d").date()
            dte = (expiration_day - entry_day).days

            return {
                "expiration_date": expiration_day.isoformat(),
                "dte": dte,
                "option_conid": int(option.conId),
                "option_local_symbol": option.localSymbol or "",
            }
        finally:
            if ib.isConnected():
                ib.disconnect()

    def paste_image(self):
        image = QApplication.clipboard().image()
        if image.isNull():
            if isinstance(self.focusWidget(), QDoubleSpinBox):
                return
            QMessageBox.information(self, "No image", "Copy a PNG or screenshot first, then press Ctrl+V.")
            return
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        self.image_bytes = bytes(data)
        self.show_image(image)

    def show_image(self, image):
        pixmap = QPixmap.fromImage(image).scaled(300, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.image_preview.setPixmap(pixmap)

    def clear_image(self):
        self.image_bytes = None
        self.image_preview.clear()
        self.image_preview.setText("Paste a PNG screenshot\nCtrl + V")

    def add_trade(self):
        ticker = self.ticker_input.text().strip().upper()
        strike = self.strike_input.value()
        option_type = self.option_type_input.currentData()
        contracts = 1

        keys = ("stock_entry", "option_entry", "stock_exit", "option_exit")
        values = [self.inputs[key].value() for key in keys]

        # Preserve the existing behavior: option timestamps are captured when
        # their respective option prices are first entered.
        self.capture_price_time("option_entry", self.inputs["option_entry"].value())
        self.capture_price_time("option_exit", self.inputs["option_exit"].value())

        if not ticker:
            QMessageBox.warning(self, "Missing ticker", "Enter the underlying ticker symbol.")
            return
        if strike <= 0 or any(value <= 0 for value in values):
            QMessageBox.warning(
                self,
                "Incomplete trade",
                "Please enter a price greater than $0.00 in every price/strike field."
            )
            return

        entry_typed_at = self.price_typed_at["option_entry"]
        exit_typed_at = self.price_typed_at["option_exit"]
        if entry_typed_at is None or exit_typed_at is None:
            QMessageBox.warning(
                self,
                "Missing option timing",
                "Enter both the option entry and option exit prices before saving."
            )
            return

        length_of_trade = (exit_typed_at - entry_typed_at).total_seconds()
        if length_of_trade < 0:
            QMessageBox.warning(
                self,
                "Invalid option timing",
                "The option exit price must be entered after the option entry price."
            )
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            resolved = self.resolve_nearest_option(
                ticker=ticker,
                strike=strike,
                right=option_type,
                entry_typed_at=entry_typed_at,
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "IBKR option lookup failed",
                f"The trade was not saved because the exact option contract could not be resolved.\n\n{exc}"
            )
            return
        finally:
            QApplication.restoreOverrideCursor()

        self.db.execute(
            """
            INSERT INTO trades (
                ticker_symbol, strike, option_type, expiration_date, dte,
                option_conid, option_local_symbol, contracts,
                stock_entry, option_entry, stock_exit, option_exit,
                screenshot, created_at, option_entry_typed_at,
                option_exit_typed_at, length_of_trade_seconds
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ticker,
                strike,
                option_type,
                resolved["expiration_date"],
                resolved["dte"],
                resolved["option_conid"],
                resolved["option_local_symbol"],
                contracts,
                *values,
                self.image_bytes,
                datetime.now().astimezone().isoformat(timespec="seconds"),
                entry_typed_at.isoformat(timespec="microseconds"),
                exit_typed_at.isoformat(timespec="microseconds"),
                length_of_trade,
            ),
        )
        self.db.commit()

        self.ticker_input.clear()
        self.strike_input.setValue(0.00)
        self.option_type_input.setCurrentIndex(0)
        for field in self.inputs.values():
            field.setValue(0.00)
        self.price_typed_at = {
            "option_entry": None,
            "option_exit": None,
        }
        self.clear_image()
        self.load_trades()

        QMessageBox.information(
            self,
            "Trade saved",
            f"Resolved {ticker} {resolved['expiration_date']} {strike:g} {option_type} "
            f"(DTE {resolved['dte']}, conId {resolved['option_conid']})."
        )

    def load_trades(self):
        rows = self.db.execute(
            """
            SELECT id, ticker_symbol, option_type, strike, expiration_date, dte,
                   stock_entry, option_entry, stock_exit, option_exit,
                   screenshot, created_at
            FROM trades
            ORDER BY id DESC
            """
        ).fetchall()
        self.table.setRowCount(len(rows))
        wins = 0
        total_pnl = 0.0

        for row_index, row in enumerate(rows):
            (
                _, ticker, option_type, strike, expiration_date, dte,
                stock_entry, option_entry, stock_exit, option_exit,
                _screenshot, created_at,
            ) = row

            # One equity option contract normally represents 100 shares.
            pnl = (option_exit - option_entry) * 100
            total_pnl += pnl
            wins += pnl > 0

            type_text = "Call" if option_type == "C" else "Put" if option_type == "P" else "—"
            values = [
                datetime.fromisoformat(created_at).strftime("%b %d, %Y %I:%M %p"),
                ticker or "—",
                type_text,
                f"${strike:.2f}" if strike is not None else "—",
                expiration_date or "—",
                str(dte) if dte is not None else "—",
                f"${stock_entry:.2f}",
                f"${option_entry:.2f}",
                f"${stock_exit:.2f}",
                f"${option_exit:.2f}",
                f"{'+' if pnl >= 0 else '-'}${abs(pnl):.2f}",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 10:
                    item.setForeground(Qt.green if pnl >= 0 else Qt.red)
                self.table.setItem(row_index, column, item)

        self.table.resizeColumnsToContents()
        self.total_stat[1].setText(str(len(rows)))
        sign = "+" if total_pnl >= 0 else "-"
        self.pnl_stat[1].setText(f"{sign}${abs(total_pnl):.2f}")
        self.win_stat[1].setText(f"{round(wins / len(rows) * 100) if rows else 0}%")

    def closeEvent(self, event):
        self.db.close()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = TradeTracker()
    window.show()
    sys.exit(app.exec())
