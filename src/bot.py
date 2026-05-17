"""Main trading loop.

Each tick:
  1. Honour KILL_SWITCH and loss-streak pause.
  2. Fetch the latest candles + price.
  3. If a position is open, check SL/TP and exit if hit.
  4. Else, ask the strategy for a signal; if BUY, size + open.
  5. Log the trade to SQLite. Sleep. Repeat.

The SL/TP are enforced in code on every tick — they are NOT placed as
exchange orders. This is simpler, works identically on paper and live,
and avoids leaving stale orders behind if the bot crashes.
"""

from __future__ import annotations

import logging
import time
from typing import Callable

from src import exchange as ex
from src import storage
from src.config import Config, load_config
from src.risk import plan_long
from src.strategy import decide


log = logging.getLogger("vibebot")


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _check_exit(open_trade: storage.OpenTrade, price: float) -> str | None:
    if price <= open_trade.stop_loss_price:
        return "stop_loss"
    if price >= open_trade.take_profit_price:
        return "take_profit"
    return None


def run_once(cfg: Config, client, now_fn: Callable[[], float] = time.time) -> None:
    storage.init_db(cfg.db_path)

    candles = ex.fetch_ohlcv_df(
        client, cfg.symbol, cfg.timeframe, limit=max(cfg.slow_ma + 10, 80)
    )
    price = ex.last_price(client, cfg.symbol)

    open_pos = storage.get_open_trade(cfg.db_path, cfg.symbol)

    if open_pos is not None:
        exit_reason = _check_exit(open_pos, price)
        if exit_reason:
            log.info(
                "exit %s qty=%.8f entry=%.2f exit=%.2f reason=%s",
                cfg.symbol, open_pos.qty, open_pos.entry_price, price, exit_reason,
            )
            ex.market_sell(client, cfg.symbol, open_pos.qty)
            exit_fee = open_pos.qty * price * cfg.fee_pct
            storage.close_trade(
                cfg.db_path,
                open_pos.id,
                exit_price=price,
                exit_reason=exit_reason,
                additional_fee_usdt=exit_fee,
            )
        else:
            log.info(
                "holding %s qty=%.8f entry=%.2f now=%.2f SL=%.2f TP=%.2f",
                cfg.symbol, open_pos.qty, open_pos.entry_price, price,
                open_pos.stop_loss_price, open_pos.take_profit_price,
            )
        return

    if cfg.kill_switch:
        log.warning("KILL_SWITCH is on — refusing to open new positions.")
        return

    streak = storage.consecutive_losses(cfg.db_path, cfg.symbol)
    if streak >= cfg.max_consecutive_losses:
        log.warning(
            "loss streak %d >= %d — paused. Review trades, then clear the streak "
            "by closing a winner manually or resetting the DB.",
            streak, cfg.max_consecutive_losses,
        )
        return

    decision = decide(candles, cfg.fast_ma, cfg.slow_ma)
    log.info(
        "signal=%s price=%.2f fast=%.2f slow=%.2f reason=%s",
        decision.signal, decision.price, decision.fast_ma, decision.slow_ma,
        decision.reason,
    )
    if decision.signal != "BUY":
        return

    equity = ex.get_usdt_balance(client)
    plan = plan_long(
        equity_usdt=equity,
        entry_price=price,
        risk_pct=cfg.risk_pct,
        max_order_usdt=cfg.max_order_usdt,
        stop_loss_pct=cfg.stop_loss_pct,
        take_profit_pct=cfg.take_profit_pct,
    )
    if plan is None:
        log.info("skipping entry: equity=%.2f insufficient for a viable order", equity)
        return

    log.info(
        "entering long %s qty=%.8f notional=%.2f SL=%.2f TP=%.2f (%s)",
        cfg.symbol, plan.qty, plan.notional_usdt,
        plan.stop_loss_price, plan.take_profit_price, plan.reason,
    )
    ex.market_buy(client, cfg.symbol, plan.qty)
    entry_fee = plan.notional_usdt * cfg.fee_pct
    storage.open_trade(
        cfg.db_path,
        mode=cfg.mode,
        symbol=cfg.symbol,
        side="long",
        qty=plan.qty,
        entry_price=plan.entry_price,
        stop_loss_price=plan.stop_loss_price,
        take_profit_price=plan.take_profit_price,
        entry_fee_usdt=entry_fee,
    )


def main() -> None:
    _setup_logging()
    cfg = load_config()
    client = ex.make_exchange(cfg)
    log.info(
        "starting bot mode=%s symbol=%s tf=%s fast=%d slow=%d risk=%.2f%% cap=%.0f USDT",
        cfg.mode, cfg.symbol, cfg.timeframe, cfg.fast_ma, cfg.slow_ma,
        cfg.risk_pct * 100, cfg.max_order_usdt,
    )
    while True:
        try:
            run_once(cfg, client)
        except KeyboardInterrupt:
            log.info("stopping on Ctrl-C")
            raise
        except Exception as e:
            log.exception("tick failed: %s", e)
        time.sleep(cfg.poll_interval_seconds)


if __name__ == "__main__":
    main()
