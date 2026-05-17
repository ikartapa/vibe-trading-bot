# vibe-trading-bot

A tiny, honest crypto trading bot. Built for **learning**, not for getting rich.

If you came here hoping to turn €50 into €1000 by next month: please read this
README all the way through. The short version is "almost certainly not, and
anyone who promises otherwise is selling you something."

What this repo actually does:

- Trades **one strategy** (moving-average crossover) on **one pair**
  (BTC/USDT by default) on **Binance Spot** — paper-trading on the testnet
  by default, real money only if you flip a switch.
- Logs every trade to a local SQLite file so you can see what it did and why.
- Backtests the same strategy on historical candles so you can find out
  whether it would have made or lost money in the past **before** risking
  any in the present.
- Has a few hard-coded safety rails so a bug can't accidentally place a
  huge order or drain the account.

---

## What the strategy does (in English)

1. Every minute, the bot pulls the last ~80 hourly Bitcoin candles.
2. It calculates two moving averages: a "fast" one over the last 10 candles
   and a "slow" one over the last 30.
3. When the fast average crosses **above** the slow one (a "golden cross"),
   the bot opens a long position — it buys BTC with USDT.
4. Once in a trade, it watches the price each tick. If price drops 2% from
   entry it sells (stop-loss). If price rises 4% from entry it sells
   (take-profit). It does not check moving averages again until the trade
   closes.
5. Repeat forever.

That is the entire strategy. It is not clever. It is well-understood and
behaves the way your intuition expects, which makes it a good first bot
to run. Most published research finds that simple MA crossovers do not
reliably beat buy-and-hold on liquid pairs like BTC/USDT. **Run the
backtest. See for yourself.**

---

## Setup

You need Python 3.10+. On a fresh machine:

```bash
git clone <this repo>
cd vibe-trading-bot
python3 -m venv .venv
source .venv/bin/activate          # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Now you need Binance Testnet API keys (free, fake money):

1. Go to https://testnet.binance.vision/
2. Log in with GitHub.
3. Click **Generate HMAC_SHA256 Key**. Save both halves immediately —
   the secret is shown only once.
4. Paste them into `.env`:
   ```
   BINANCE_API_KEY=...
   BINANCE_API_SECRET=...
   MODE=paper
   ```

The testnet gives you a generous fake USDT balance to play with. No real
money involved.

---

## Step 1 — Backtest

Before letting the bot place even a paper-trade, see how it would have done
on the last few weeks of real history:

```bash
python -m scripts.run_backtest --limit 2000 --balance 50
```

Read the output carefully. The most important line is:

```
buy & hold      ...   (+X.XX%)
strategy end    ...   (+Y.YY%)
```

If `Y < X`, the bot lost to a strategy of "buy BTC and do nothing." That
is the *normal* result, not a failure of the code — it's the strategy
itself. A few things to try:

```bash
# Slower signals, fewer (more confident) trades
python -m scripts.run_backtest --limit 2000 --balance 50 --fast 20 --slow 50

# Less noise — look at 4h candles instead of 1h
python -m scripts.run_backtest --limit 2000 --balance 50 --timeframe 4h

# Wider stops
python -m scripts.run_backtest --limit 2000 --balance 50 --sl 0.03 --tp 0.06
```

If nothing beats buy-and-hold across a few timeframes, the honest answer
is: this strategy probably doesn't have edge on this pair right now.
Options at that point:

- **Just DCA into BTC.** Dollar-cost averaging — buying a fixed amount
  on a fixed schedule — has historically beaten most active strategies
  for ordinary retail investors.
- **Try a different strategy.** Mean-reversion (e.g. Bollinger Bands)
  behaves very differently from trend-following. We can add one next.
- **Accept the lesson.** "Most retail algos lose to passive holding"
  is one of the most well-documented findings in finance. Knowing it
  first-hand is worth more than the €50.

---

## Step 2 — Paper trading

Once a backtest looks reasonable (and only then), run the bot live against
the testnet:

```bash
python -m scripts.run_bot
```

It will log every signal and trade to the console. Leave it running for
**1–2 weeks** on the testnet. Then:

```bash
python -m scripts.show_trades
```

…to see what it actually did. Compare to what the backtest predicted.
Live results that wildly diverge from the backtest are a red flag — it
usually means the backtest is overfit or didn't model fees/slippage
honestly enough.

---

## Step 3 — Tiny live trial (only if paper went well)

Only after 1–2 weeks of paper trading with sensible-looking results:

1. Generate a real Binance API key with **Spot trading enabled, withdrawals
   DISABLED**. The bot never needs withdrawal permission. If it asks for
   withdrawal permission, that's a bug — don't grant it.
2. Fund the account with **€10–€20**, not the full €50. You are buying
   information about how the bot behaves on real money, not trying to
   make a profit yet.
3. In `.env`, set:
   ```
   MODE=live
   BINANCE_API_KEY=<your real key>
   BINANCE_API_SECRET=<your real secret>
   ```
4. Run the bot. Watch it for at least a few days.

---

## Safety rails

The bot has a few hard limits that the strategy logic cannot override:

- **`KILL_SWITCH=1`** — refuses to open new positions. Existing SL/TP still
  fires so an open trade can still exit. Use this if you want to stop
  trading but not abandon an open position.
- **`MAX_ORDER_USDT=25`** — hard ceiling on the notional value of any
  single order. Even if equity, sizing, or fat-fingering go haywire,
  the order can't exceed this.
- **`MAX_CONSECUTIVE_LOSSES=3`** — after 3 losing trades in a row, the
  bot auto-pauses. To resume, review the trades and either close out
  manually or reset the DB.
- **No withdrawal permission required**. Don't grant it on the API key.

---

## Files

```
src/
  config.py       env-var loading + validation
  exchange.py     ccxt wrapper, paper/live switch
  strategy.py     pure function: candles -> BUY/HOLD
  risk.py         position sizing
  storage.py      SQLite trade log
  bot.py          main loop
  backtest.py     historical simulator
scripts/
  run_bot.py      python -m scripts.run_bot
  run_backtest.py python -m scripts.run_backtest --limit 2000 --balance 50
  show_trades.py  python -m scripts.show_trades
Dockerfile        container image (for Fly.io or any host)
fly.toml          Fly.io deployment config (Frankfurt region)
```

---

## Deploying to Fly.io (later)

Only worth doing once you trust the bot enough to leave it running 24/7.

```bash
fly auth login
# edit fly.toml and replace REPLACE_WITH_YOUR_APP_NAME with something unique
fly launch --no-deploy --copy-config
fly secrets set \
    BINANCE_API_KEY=... \
    BINANCE_API_SECRET=... \
    MODE=paper
fly volumes create trade_data --region fra --size 1
fly deploy
fly logs           # watch the bot
```

The free tier in Frankfurt (`fra`) is more than enough for one trading
loop.

---

## What this bot will not do

- Use leverage, margin, or futures. Spot only.
- Trade multiple pairs (yet). One symbol at a time keeps things simple.
- Phone-home, send your keys anywhere, or auto-update.
- Promise you a return. Past performance, even backtested, doesn't predict
  future returns — especially when the past you tested on is the recent
  past you cherry-picked.

---

## Honest disclaimer

This is educational software. It will lose money sometimes. It might lose
money most of the time. Run the backtests, run the paper trading, and only
risk what you can comfortably lose. There is no algorithmic strategy that
turns €50 into €1000 reliably, and the people on the internet who say
otherwise are either lying, selling a course, or about to be.
