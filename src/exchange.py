"""ccxt wrapper for Binance — handles the paper-vs-live switch in one place."""

from __future__ import annotations

from typing import Any

import ccxt
import pandas as pd

from src.config import Config


def make_exchange(cfg: Config) -> ccxt.binance:
    """Construct a Binance ccxt client wired to either testnet or production.

    The bot key MUST NOT have withdrawal permission. Spot trading only.
    """
    client = ccxt.binance(
        {
            "apiKey": cfg.api_key,
            "secret": cfg.api_secret,
            "enableRateLimit": True,
            "options": {"defaultType": "spot"},
        }
    )
    if not cfg.is_live:
        client.set_sandbox_mode(True)
    return client


def fetch_ohlcv_df(
    client: ccxt.binance,
    symbol: str,
    timeframe: str,
    limit: int = 200,
) -> pd.DataFrame:
    """Fetch candles and return a DataFrame indexed by UTC timestamp."""
    rows = client.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    df = df.set_index("ts")
    return df


def get_usdt_balance(client: ccxt.binance) -> float:
    """Free USDT balance available for opening a new position."""
    bal = client.fetch_balance()
    return float(bal.get("USDT", {}).get("free", 0.0) or 0.0)


def get_base_balance(client: ccxt.binance, symbol: str) -> float:
    """Free balance of the base asset of `symbol` (e.g. BTC for BTC/USDT)."""
    base = symbol.split("/")[0]
    bal = client.fetch_balance()
    return float(bal.get(base, {}).get("free", 0.0) or 0.0)


def market_buy(client: ccxt.binance, symbol: str, qty: float) -> dict[str, Any]:
    return client.create_order(symbol, "market", "buy", qty)


def market_sell(client: ccxt.binance, symbol: str, qty: float) -> dict[str, Any]:
    return client.create_order(symbol, "market", "sell", qty)


def last_price(client: ccxt.binance, symbol: str) -> float:
    t = client.fetch_ticker(symbol)
    return float(t["last"])
