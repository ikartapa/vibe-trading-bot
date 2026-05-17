"""Environment-variable loading and validation.

All bot behavior is controlled through env vars (or a .env file). This module
is the single place those values get parsed and sanity-checked, so the rest
of the code can trust a typed `Config` object.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from dotenv import load_dotenv


def _bool(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _float(name: str, default: str) -> float:
    raw = os.getenv(name, default).strip()
    try:
        return float(raw)
    except ValueError as e:
        raise ValueError(f"env var {name} must be a number, got {raw!r}") from e


def _int(name: str, default: str) -> int:
    raw = os.getenv(name, default).strip()
    try:
        return int(raw)
    except ValueError as e:
        raise ValueError(f"env var {name} must be an integer, got {raw!r}") from e


@dataclass(frozen=True)
class Config:
    api_key: str
    api_secret: str
    mode: Literal["paper", "live"]
    symbol: str
    timeframe: str
    fast_ma: int
    slow_ma: int
    risk_pct: float
    max_order_usdt: float
    stop_loss_pct: float
    take_profit_pct: float
    kill_switch: bool
    max_consecutive_losses: int
    poll_interval_seconds: int
    db_path: str
    fee_pct: float

    @property
    def is_live(self) -> bool:
        return self.mode == "live"


def load_config(require_keys: bool = True) -> Config:
    load_dotenv()

    mode_raw = os.getenv("MODE", "paper").strip().lower()
    if mode_raw not in ("paper", "live"):
        raise ValueError(f"MODE must be 'paper' or 'live', got {mode_raw!r}")

    api_key = os.getenv("BINANCE_API_KEY", "").strip()
    api_secret = os.getenv("BINANCE_API_SECRET", "").strip()
    if require_keys and (not api_key or not api_secret):
        raise ValueError(
            "BINANCE_API_KEY and BINANCE_API_SECRET must be set. "
            "Copy .env.example to .env and paste your testnet keys from "
            "https://testnet.binance.vision/"
        )

    fast = _int("FAST_MA", "10")
    slow = _int("SLOW_MA", "30")
    if fast >= slow:
        raise ValueError(f"FAST_MA ({fast}) must be less than SLOW_MA ({slow})")

    cfg = Config(
        api_key=api_key,
        api_secret=api_secret,
        mode=mode_raw,  # type: ignore[arg-type]
        symbol=os.getenv("SYMBOL", "BTC/USDT").strip().upper(),
        timeframe=os.getenv("TIMEFRAME", "1h").strip(),
        fast_ma=fast,
        slow_ma=slow,
        risk_pct=_float("RISK_PCT", "0.01"),
        max_order_usdt=_float("MAX_ORDER_USDT", "25"),
        stop_loss_pct=_float("STOP_LOSS_PCT", "0.02"),
        take_profit_pct=_float("TAKE_PROFIT_PCT", "0.04"),
        kill_switch=_bool("KILL_SWITCH", "0"),
        max_consecutive_losses=_int("MAX_CONSECUTIVE_LOSSES", "3"),
        poll_interval_seconds=_int("POLL_INTERVAL_SECONDS", "60"),
        db_path=os.getenv("DB_PATH", "data/trades.db").strip(),
        fee_pct=_float("FEE_PCT", "0.001"),
    )

    if not (0 < cfg.risk_pct <= 0.1):
        raise ValueError(
            f"RISK_PCT must be in (0, 0.1]. {cfg.risk_pct} is either invalid or "
            f"reckless — risking more than 10% per trade is a one-way ticket."
        )
    if cfg.max_order_usdt <= 0:
        raise ValueError("MAX_ORDER_USDT must be > 0")
    if not (0 < cfg.stop_loss_pct < 1):
        raise ValueError("STOP_LOSS_PCT must be in (0, 1)")
    if not (0 < cfg.take_profit_pct < 1):
        raise ValueError("TAKE_PROFIT_PCT must be in (0, 1)")

    return cfg
