"""Moving-average crossover signal.

Pedagogical baseline only — not picked because it's profitable. Picked because
it's simple enough to read in one sitting and behaves in ways that match how
the user intuitively expects a trend-following bot to behave (buy on the way
up, sit out on the way down). Whether it actually has edge on a given pair
and timeframe is exactly what the backtester is for.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import pandas as pd

Signal = Literal["BUY", "HOLD"]


@dataclass(frozen=True)
class StrategyDecision:
    signal: Signal
    fast_ma: float
    slow_ma: float
    price: float
    reason: str


def add_indicators(df: pd.DataFrame, fast: int, slow: int) -> pd.DataFrame:
    out = df.copy()
    out["fast_ma"] = out["close"].rolling(fast).mean()
    out["slow_ma"] = out["close"].rolling(slow).mean()
    return out


def decide(df: pd.DataFrame, fast: int, slow: int) -> StrategyDecision:
    """Look at the last two completed candles and emit BUY on a golden cross.

    A "golden cross" = fast MA was at-or-below slow MA on the previous bar
    AND is now above it on the latest bar. That's the entry trigger.
    Exits are handled by SL/TP in the bot loop, not by this function.
    """
    if len(df) < slow + 2:
        return StrategyDecision(
            signal="HOLD",
            fast_ma=float("nan"),
            slow_ma=float("nan"),
            price=float(df["close"].iloc[-1]) if len(df) else float("nan"),
            reason=f"not enough candles yet ({len(df)} < {slow + 2})",
        )

    enriched = add_indicators(df, fast, slow)
    prev = enriched.iloc[-2]
    curr = enriched.iloc[-1]
    price = float(curr["close"])

    crossed_up = prev["fast_ma"] <= prev["slow_ma"] and curr["fast_ma"] > curr["slow_ma"]
    if crossed_up:
        return StrategyDecision(
            signal="BUY",
            fast_ma=float(curr["fast_ma"]),
            slow_ma=float(curr["slow_ma"]),
            price=price,
            reason=f"golden cross (fast {curr['fast_ma']:.2f} > slow {curr['slow_ma']:.2f})",
        )

    return StrategyDecision(
        signal="HOLD",
        fast_ma=float(curr["fast_ma"]),
        slow_ma=float(curr["slow_ma"]),
        price=price,
        reason="no crossover this bar",
    )
