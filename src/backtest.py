"""Historical replay of the MA-crossover strategy with fee modelling.

Inputs an OHLCV DataFrame and the same config knobs the live bot uses,
returns a `BacktestResult` with per-trade records and equity-curve stats.

The simulation is deliberately simple:
  - Decisions are made on close. Fills happen at the same close (no
    intra-bar modelling). This is generous; real fills are worse.
  - Stop-loss and take-profit are checked against the NEXT bar's low/high,
    so a bar that touches both SL and TP is resolved as SL (the pessimistic
    assumption — we can't know which came first inside the bar).
  - Fees applied on entry and exit at FEE_PCT.

`buy_and_hold_return` is reported alongside the strategy return so the user
can immediately see whether the bot beat just sitting in BTC.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from src.strategy import add_indicators


@dataclass
class BacktestTrade:
    entry_idx: int
    entry_ts: pd.Timestamp
    entry_price: float
    exit_idx: int
    exit_ts: pd.Timestamp
    exit_price: float
    exit_reason: str
    qty: float
    pnl_usdt: float
    pnl_pct: float
    fees_usdt: float


@dataclass
class BacktestResult:
    starting_balance: float
    ending_balance: float
    buy_and_hold_balance: float
    trades: list[BacktestTrade] = field(default_factory=list)
    bars: int = 0

    @property
    def strategy_return_pct(self) -> float:
        if self.starting_balance == 0:
            return 0.0
        return (self.ending_balance / self.starting_balance - 1.0) * 100

    @property
    def buy_and_hold_return_pct(self) -> float:
        if self.starting_balance == 0:
            return 0.0
        return (self.buy_and_hold_balance / self.starting_balance - 1.0) * 100

    @property
    def wins(self) -> int:
        return sum(1 for t in self.trades if t.pnl_usdt > 0)

    @property
    def losses(self) -> int:
        return sum(1 for t in self.trades if t.pnl_usdt <= 0)

    @property
    def win_rate(self) -> float:
        n = len(self.trades)
        return (self.wins / n * 100) if n else 0.0

    @property
    def max_drawdown_pct(self) -> float:
        """Largest peak-to-trough equity drop, expressed as a percentage."""
        if not self.trades:
            return 0.0
        eq = self.starting_balance
        peak = eq
        worst = 0.0
        for t in self.trades:
            eq += t.pnl_usdt
            peak = max(peak, eq)
            dd = (eq / peak - 1.0) * 100 if peak else 0.0
            worst = min(worst, dd)
        return worst


def run_backtest(
    df: pd.DataFrame,
    *,
    starting_balance: float,
    fast: int,
    slow: int,
    risk_pct: float,
    max_order_usdt: float,
    stop_loss_pct: float,
    take_profit_pct: float,
    fee_pct: float,
) -> BacktestResult:
    if len(df) < slow + 2:
        return BacktestResult(
            starting_balance=starting_balance,
            ending_balance=starting_balance,
            buy_and_hold_balance=starting_balance,
            bars=len(df),
        )

    enriched = add_indicators(df, fast, slow)
    if enriched.index.name is None:
        enriched.index.name = "ts"
    ts_col = enriched.index.name
    enriched = enriched.reset_index()
    balance = starting_balance
    trades: list[BacktestTrade] = []
    open_pos: dict | None = None

    for i in range(slow + 1, len(enriched)):
        bar = enriched.iloc[i]

        if open_pos is not None:
            hit_sl = bar["low"] <= open_pos["sl"]
            hit_tp = bar["high"] >= open_pos["tp"]
            exit_price: float | None = None
            reason = ""
            if hit_sl and hit_tp:
                exit_price = open_pos["sl"]
                reason = "stop_loss"  # pessimistic: assume SL hit first
            elif hit_sl:
                exit_price = open_pos["sl"]
                reason = "stop_loss"
            elif hit_tp:
                exit_price = open_pos["tp"]
                reason = "take_profit"

            if exit_price is not None:
                qty = open_pos["qty"]
                exit_fee = qty * exit_price * fee_pct
                gross = (exit_price - open_pos["entry_price"]) * qty
                pnl = gross - exit_fee  # entry fee already deducted
                balance += pnl
                trades.append(
                    BacktestTrade(
                        entry_idx=open_pos["entry_idx"],
                        entry_ts=open_pos["entry_ts"],
                        entry_price=open_pos["entry_price"],
                        exit_idx=i,
                        exit_ts=bar[ts_col],
                        exit_price=exit_price,
                        exit_reason=reason,
                        qty=qty,
                        pnl_usdt=pnl,
                        pnl_pct=(exit_price / open_pos["entry_price"] - 1.0),
                        fees_usdt=open_pos["entry_fee"] + exit_fee,
                    )
                )
                open_pos = None
                continue  # don't also enter on the bar we just exited

        if open_pos is None:
            prev = enriched.iloc[i - 1]
            curr = bar
            crossed_up = (
                prev["fast_ma"] <= prev["slow_ma"]
                and curr["fast_ma"] > curr["slow_ma"]
            )
            if not crossed_up:
                continue

            entry_price = float(curr["close"])
            per_unit_risk = entry_price * stop_loss_pct
            risk_budget = balance * risk_pct
            risk_qty = risk_budget / per_unit_risk if per_unit_risk else 0
            cap_qty = max_order_usdt / entry_price
            afford_qty = balance / entry_price
            qty = min(risk_qty, cap_qty, afford_qty)
            notional = qty * entry_price
            if notional < 5:
                continue

            entry_fee = notional * fee_pct
            balance -= entry_fee
            open_pos = {
                "entry_idx": i,
                "entry_ts": curr[ts_col],
                "entry_price": entry_price,
                "qty": qty,
                "sl": entry_price * (1 - stop_loss_pct),
                "tp": entry_price * (1 + take_profit_pct),
                "entry_fee": entry_fee,
            }

    # If still in a position at the end, mark-to-market at the final close
    # so the ending balance reflects unrealized PnL.
    ending_balance = balance
    if open_pos is not None:
        final_price = float(enriched.iloc[-1]["close"])
        ending_balance += (final_price - open_pos["entry_price"]) * open_pos["qty"]

    first_price = float(enriched.iloc[slow + 1]["close"])
    last_price = float(enriched.iloc[-1]["close"])
    bh_balance = starting_balance * (last_price / first_price)

    return BacktestResult(
        starting_balance=starting_balance,
        ending_balance=ending_balance,
        buy_and_hold_balance=bh_balance,
        trades=trades,
        bars=len(enriched),
    )
