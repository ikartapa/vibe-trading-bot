"""Pull historical candles from Binance and replay the strategy on them.

Usage:
    python -m scripts.run_backtest --limit 2000 --balance 50
"""

from __future__ import annotations

import argparse

from src import exchange as ex
from src.backtest import run_backtest
from src.config import load_config


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Backtest the MA crossover strategy.")
    p.add_argument("--limit", type=int, default=1000,
                   help="Number of historical candles to fetch (max 1000 per API call; "
                        "ccxt will paginate above that).")
    p.add_argument("--balance", type=float, default=50.0,
                   help="Starting balance in USDT.")
    p.add_argument("--symbol", type=str, default=None,
                   help="Override SYMBOL from .env.")
    p.add_argument("--timeframe", type=str, default=None,
                   help="Override TIMEFRAME from .env (e.g. 15m, 1h, 4h, 1d).")
    p.add_argument("--fast", type=int, default=None, help="Override FAST_MA.")
    p.add_argument("--slow", type=int, default=None, help="Override SLOW_MA.")
    p.add_argument("--sl", type=float, default=None, help="Override STOP_LOSS_PCT.")
    p.add_argument("--tp", type=float, default=None, help="Override TAKE_PROFIT_PCT.")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    cfg = load_config(require_keys=False)

    symbol = args.symbol or cfg.symbol
    timeframe = args.timeframe or cfg.timeframe
    fast = args.fast or cfg.fast_ma
    slow = args.slow or cfg.slow_ma
    sl = args.sl if args.sl is not None else cfg.stop_loss_pct
    tp = args.tp if args.tp is not None else cfg.take_profit_pct

    if fast >= slow:
        raise SystemExit(f"--fast ({fast}) must be < --slow ({slow})")

    print(f"fetching {args.limit} {timeframe} candles for {symbol}…")
    client = ex.make_exchange(cfg)
    df = ex.fetch_ohlcv_df(client, symbol, timeframe, limit=args.limit)
    print(f"got {len(df)} candles from {df.index[0]} to {df.index[-1]}")

    result = run_backtest(
        df,
        starting_balance=args.balance,
        fast=fast,
        slow=slow,
        risk_pct=cfg.risk_pct,
        max_order_usdt=cfg.max_order_usdt,
        stop_loss_pct=sl,
        take_profit_pct=tp,
        fee_pct=cfg.fee_pct,
    )

    print()
    print("=" * 64)
    print(f"  symbol         {symbol}  timeframe {timeframe}")
    print(f"  fast={fast} slow={slow} sl={sl:.3f} tp={tp:.3f} fee={cfg.fee_pct:.4f}")
    print(f"  bars           {result.bars}")
    print(f"  trades         {len(result.trades)}  (wins {result.wins}  losses {result.losses})")
    print(f"  win rate       {result.win_rate:.1f}%")
    print(f"  max drawdown   {result.max_drawdown_pct:.2f}%")
    print()
    print(f"  starting       {result.starting_balance:>10.2f} USDT")
    print(f"  strategy end   {result.ending_balance:>10.2f} USDT   "
          f"({result.strategy_return_pct:+.2f}%)")
    print(f"  buy & hold     {result.buy_and_hold_balance:>10.2f} USDT   "
          f"({result.buy_and_hold_return_pct:+.2f}%)")
    print("=" * 64)

    if result.strategy_return_pct < result.buy_and_hold_return_pct:
        diff = result.buy_and_hold_return_pct - result.strategy_return_pct
        print()
        print(f"  ⚠  strategy underperformed buy-and-hold by {diff:.2f} percentage points.")
        print("     On this slice of history, doing nothing beat the bot.")
        print("     Try different params, a different pair, or accept that this")
        print("     particular strategy may not have edge here.")

    if result.trades:
        print()
        print("  last 5 trades:")
        for t in result.trades[-5:]:
            print(f"    {t.entry_ts.strftime('%Y-%m-%d %H:%M')} -> "
                  f"{t.exit_ts.strftime('%Y-%m-%d %H:%M')}  "
                  f"{t.exit_reason:<12}  "
                  f"pnl {t.pnl_usdt:+.3f} ({t.pnl_pct * 100:+.2f}%)")


if __name__ == "__main__":
    main()
