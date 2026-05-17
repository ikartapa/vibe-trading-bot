"""Print a human-readable summary of trades from the local SQLite log.

Usage:
    python -m scripts.show_trades
    python -m scripts.show_trades --symbol BTC/USDT
"""

from __future__ import annotations

import argparse

from src import storage
from src.config import load_config


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Show logged trades.")
    p.add_argument("--symbol", type=str, default=None,
                   help="Filter to a single symbol (default: all).")
    return p.parse_args()


def _fmt(v, prec: int = 2, default: str = "—") -> str:
    if v is None:
        return default
    try:
        return f"{float(v):.{prec}f}"
    except (TypeError, ValueError):
        return str(v)


def main() -> None:
    args = parse_args()
    cfg = load_config(require_keys=False)
    storage.init_db(cfg.db_path)

    rows = storage.all_trades(cfg.db_path, symbol=args.symbol)
    if not rows:
        print("no trades yet.")
        return

    print(f"{'id':>4}  {'mode':<5}  {'symbol':<10}  {'qty':>10}  "
          f"{'entry':>9}  {'exit':>9}  {'pnl USDT':>10}  {'pnl %':>8}  reason")
    print("-" * 96)

    total_pnl = 0.0
    closed = 0
    wins = 0
    for r in rows:
        pnl = r.get("pnl_usdt")
        if pnl is not None:
            total_pnl += float(pnl)
            closed += 1
            if float(pnl) > 0:
                wins += 1
        pnl_pct = r.get("pnl_pct")
        pnl_pct_str = f"{float(pnl_pct) * 100:+.2f}%" if pnl_pct is not None else "—"
        print(
            f"{r['id']:>4}  {r['mode']:<5}  {r['symbol']:<10}  "
            f"{_fmt(r['qty'], 6):>10}  {_fmt(r['entry_price']):>9}  "
            f"{_fmt(r.get('exit_price')):>9}  "
            f"{_fmt(pnl, 3):>10}  {pnl_pct_str:>8}  {r.get('exit_reason') or 'OPEN'}"
        )

    print("-" * 96)
    win_rate = (wins / closed * 100) if closed else 0.0
    print(f"closed trades: {closed}  wins: {wins}  win rate: {win_rate:.1f}%  "
          f"total pnl: {total_pnl:+.3f} USDT")


if __name__ == "__main__":
    main()
