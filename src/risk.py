"""Position sizing and SL/TP price computation.

Order size is the smaller of:
  1. The qty whose stop-loss distance equals RISK_PCT of account equity.
  2. The qty whose notional value equals MAX_ORDER_USDT.
  3. The qty the account can actually afford right now.

This means even a buggy strategy or a wrong-by-100x equity reading can't
place an order bigger than MAX_ORDER_USDT — that ceiling is enforced in
math, not policy.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PositionPlan:
    qty: float
    entry_price: float
    stop_loss_price: float
    take_profit_price: float
    notional_usdt: float
    risk_usdt: float
    reason: str


def plan_long(
    equity_usdt: float,
    entry_price: float,
    risk_pct: float,
    max_order_usdt: float,
    stop_loss_pct: float,
    take_profit_pct: float,
) -> PositionPlan | None:
    """Return a sized long-entry plan, or None if the trade isn't worth taking."""
    if equity_usdt <= 0 or entry_price <= 0:
        return None

    risk_budget = equity_usdt * risk_pct
    per_unit_risk = entry_price * stop_loss_pct
    if per_unit_risk <= 0:
        return None

    risk_based_qty = risk_budget / per_unit_risk
    cap_qty = max_order_usdt / entry_price
    afford_qty = equity_usdt / entry_price

    qty = min(risk_based_qty, cap_qty, afford_qty)
    notional = qty * entry_price

    # Binance minimum notional on most pairs is ~5 USDT. Skip dust trades —
    # the fees would eat the entire expected edge.
    if notional < 5:
        return None

    reasons = []
    if qty == risk_based_qty:
        reasons.append("sized by risk budget")
    if qty == cap_qty:
        reasons.append("capped by MAX_ORDER_USDT")
    if qty == afford_qty:
        reasons.append("capped by available balance")

    return PositionPlan(
        qty=qty,
        entry_price=entry_price,
        stop_loss_price=entry_price * (1 - stop_loss_pct),
        take_profit_price=entry_price * (1 + take_profit_pct),
        notional_usdt=notional,
        risk_usdt=qty * per_unit_risk,
        reason=", ".join(reasons),
    )
