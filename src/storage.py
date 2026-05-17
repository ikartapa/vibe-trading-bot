"""SQLite trade log + open-position tracker.

One table, one row per trade. Open trades have NULL exit fields. Closing
a trade UPDATEs those fields rather than INSERTing a second row, which
keeps reporting trivial.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterator


SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    mode            TEXT    NOT NULL,
    symbol          TEXT    NOT NULL,
    side            TEXT    NOT NULL,
    qty             REAL    NOT NULL,
    entry_price     REAL    NOT NULL,
    stop_loss_price REAL    NOT NULL,
    take_profit_price REAL  NOT NULL,
    entry_ts        TEXT    NOT NULL,
    exit_price      REAL,
    exit_ts         TEXT,
    exit_reason     TEXT,
    pnl_usdt        REAL,
    pnl_pct         REAL,
    fees_usdt       REAL
);
CREATE INDEX IF NOT EXISTS idx_trades_open
    ON trades(symbol) WHERE exit_ts IS NULL;
CREATE INDEX IF NOT EXISTS idx_trades_closed_ts
    ON trades(exit_ts) WHERE exit_ts IS NOT NULL;
"""


@dataclass
class OpenTrade:
    id: int
    mode: str
    symbol: str
    side: str
    qty: float
    entry_price: float
    stop_loss_price: float
    take_profit_price: float
    entry_ts: str


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect(db_path: str) -> Iterator[sqlite3.Connection]:
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: str) -> None:
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


def get_open_trade(db_path: str, symbol: str) -> OpenTrade | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT id, mode, symbol, side, qty, entry_price, "
            "stop_loss_price, take_profit_price, entry_ts "
            "FROM trades WHERE symbol = ? AND exit_ts IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (symbol,),
        ).fetchone()
    if not row:
        return None
    return OpenTrade(**dict(row))


def open_trade(
    db_path: str,
    *,
    mode: str,
    symbol: str,
    side: str,
    qty: float,
    entry_price: float,
    stop_loss_price: float,
    take_profit_price: float,
    entry_fee_usdt: float,
) -> int:
    with connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO trades (mode, symbol, side, qty, entry_price, "
            "stop_loss_price, take_profit_price, entry_ts, fees_usdt) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                mode,
                symbol,
                side,
                qty,
                entry_price,
                stop_loss_price,
                take_profit_price,
                _utcnow_iso(),
                entry_fee_usdt,
            ),
        )
        return int(cur.lastrowid)


def close_trade(
    db_path: str,
    trade_id: int,
    *,
    exit_price: float,
    exit_reason: str,
    additional_fee_usdt: float,
) -> None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT qty, entry_price, fees_usdt FROM trades WHERE id = ?",
            (trade_id,),
        ).fetchone()
        if not row:
            raise ValueError(f"trade {trade_id} not found")
        qty = float(row["qty"])
        entry = float(row["entry_price"])
        prior_fees = float(row["fees_usdt"] or 0.0)
        total_fees = prior_fees + additional_fee_usdt
        gross_pnl = (exit_price - entry) * qty
        pnl = gross_pnl - additional_fee_usdt  # entry fee already deducted at open
        pnl_pct = (exit_price / entry - 1.0) if entry else 0.0
        conn.execute(
            "UPDATE trades SET exit_price = ?, exit_ts = ?, exit_reason = ?, "
            "pnl_usdt = ?, pnl_pct = ?, fees_usdt = ? WHERE id = ?",
            (
                exit_price,
                _utcnow_iso(),
                exit_reason,
                pnl,
                pnl_pct,
                total_fees,
                trade_id,
            ),
        )


def consecutive_losses(db_path: str, symbol: str) -> int:
    """Count losing closed trades on this symbol going back from the most recent
    until we hit a winning (or breakeven) trade."""
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT pnl_usdt FROM trades "
            "WHERE symbol = ? AND exit_ts IS NOT NULL "
            "ORDER BY id DESC",
            (symbol,),
        ).fetchall()
    streak = 0
    for r in rows:
        pnl = r["pnl_usdt"]
        if pnl is None or pnl >= 0:
            break
        streak += 1
    return streak


def all_trades(db_path: str, symbol: str | None = None) -> list[dict]:
    with connect(db_path) as conn:
        if symbol:
            rows = conn.execute(
                "SELECT * FROM trades WHERE symbol = ? ORDER BY id DESC",
                (symbol,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM trades ORDER BY id DESC"
            ).fetchall()
    return [dict(r) for r in rows]
