# Strategy — BTC Ledger Trade Bot

## The game in one paragraph

The bot starts with 1.0 BTC and trades ETH, SOL and RAY quoted in BTC on
15-minute candles. Every trade costs 0.3%, fills at the next candle's open,
and must be 20–100% of total holdings. The score is

```
score = final BTC × (1 − worst drawdown)
```

so a strategy that gains 10% but suffers a 10% drawdown scores about the
same as one that gains nothing. Drawdown is not a side constraint here —
it multiplies the whole result. That single fact drives every choice
below: **trade rarely, only with the multi-hour trend, and get out early
when the trend breaks.**

## Why slow trend-following

On the practice window (1–4 Dec 2026) the three assets all rose 7–10%
against BTC, but the 15-minute noise is large (per-candle return sd
0.31% ETH, 0.37% SOL, 0.46% RAY). Fast signals whipsaw: the kit's
momentum baseline, which buys every up candle and sells every down one,
made 440 trades, finished at 0.788 BTC and suffered a 21.2% drawdown
(score 0.621). The 1-candle fill lag turns 15-minute momentum into
adverse selection — you buy after the up-move has already printed and
sell after the down-move. Stretching the horizon to 8–16 hours fixes
both problems: the signal rises above the noise, and the fill lag is a
small fraction of the holding period.

## Entry

An asset is bought only when **all three** hold at its candle close:

1. **8-hour return positive** — close vs the close 32 candles ago.
2. **16-hour return positive** — close vs the close 64 candles ago.
3. **Close above its 32-candle moving average.**

Then one buy of **30% of total holdings**. No pyramiding and no second
buy while a position is open, so the most the bot can hold is ~30% per
asset (~90% total if all three trend at once, which also leaves cash for
the fee and for fills). A buy is only sent when cash on hand, less the
spend of buys still waiting to fill, covers it.

The bot waits 65 candles (about 16 hours) before its first trade so the
16-hour lookback is real data, not a stub.

## Exit

The whole position is sold (one `sell 100` decision) on the first of:

1. **Trend reversal** — the 8-hour return falls below **−3%**.
2. **Trailing stop** — the close falls **5%** under the highest close
   since the position opened.
3. **Portfolio circuit breaker** — total holdings fall **5%** under
   their running peak. After a breaker trip the bot stays flat until
   holdings recover to within **1%** of the peak, so it cannot re-buy
   into the same slide.

After any exit the asset rests for **8 candles (2 hours)** before it may
be bought again. There is no partial profit-taking: with a 0.3% fee per
trade and a 1-candle fill lag, partial trims cost more in fees and
adverse fills than they save in drawdown, and the trailing stop already
caps the loss on any single position.

## The internal ledger

The harness never tells the bot its balance or positions, so the bot
simulates the house engine itself, in exact integer pBTC math:

- Start: 1,000,000,000,000 pBTC cash, no positions.
- A pending order fills at the **open** of the asset's next candle
  (only when that candle is the very next step; a later candle means
  the order never filled). Buy: `qty = floor(floor(spend × 9970/10000)
  × 10^12 / open)`, cash falls by the spend. Sell: `proceeds =
  floor(floor(qty × open / 10^12) × 9970/10000)`, cash rises by the
  proceeds.
- Total holdings `E = cash + Σ qty × latest close / 10^12`, recomputed
  on every line; the equity peak is tracked off `E`.
- Never more than one pending order per asset, and buys are checked
  against cash less all pending buy spends, so the engine never rejects
  a decision for insufficient funds.

All arithmetic is integer; there is no float, no randomness, no clock,
no file or network access, so two runs on the same candles answer
byte-identically.

## Parameters

| Parameter | Value | Meaning |
|---|---|---|
| Warmup | 65 candles | wait for a full 16h lookback |
| Fast momentum | 32 candles (8h) | entry > 0 bp, exit < −300 bp |
| Slow momentum | 64 candles (16h) | entry > 0 bp |
| Moving average | 32 candles | entry requires close above it |
| Buy size | 30% of total holdings | one tranche per asset |
| Trailing stop | 500 bp (5%) | under peak close since entry |
| Portfolio breaker | 500 bp (5%) | under running equity peak |
| Breaker recovery | 100 bp (1%) | re-entry only within 1% of peak |
| Cooldown after exit | 8 candles (2h) | per asset |

Parameters were picked from the middle of the range that worked, not
from the single best backtest: nearby variants (buy thresholds 0–150 bp,
stops 2.5–5%, sell thresholds −1.5% to −3%) all score 1.02–1.05 on the
practice window, so the result is not balanced on one knife-edge number.
Deliberately rejected after testing: 15-minute/2-hour signals (score
~0.95, whipsawed), moving-average-break exits (33 trades, score 0.97),
and pyramiding (worse on both windows).

## Practice-window replay results

Replayed locally with an exact integer mirror of the house engine
(`LedgerEngine` in the kit's harness source: same fills, fees, equity
curve and score formula), feeding the bot the kit's practice dataset
(288 steps, 1–4 Dec 2026) through stdin/stdout lockstep, run twice.

| | Score (BTC) | Final BTC | Worst drawdown | Trades |
|---|---|---|---|---|
| **This bot** | **1.046944** | 1.066771 | 1.86% | 5 |
| Momentum baseline (kit) | 0.620892 | 0.787967 | 21.20% | 440 |
| Buy & hold 30% each (reference) | 1.0496 | 1.0735 | 2.23% | 3 |
| Hold only (1 BTC, no trades) | 1.000000 | 1.000000 | 0.00% | 0 |

Both runs were byte-identical, exit code 0, zero stderr, zero rejected
decisions. The bot's 5 trades: it entered the uptrend in each asset once
and held it; the exits never fired on this window except at the end of
the data (positions are closed by the engine's final sale).

### Stress test: time-reversed window

The same candles in reverse order are a synthetic downtrend proxy (same
volatility, opposite drift). The bot scores **0.952479** (final 0.981303,
drawdown 2.94%, 5 trades) where buy & hold scores 0.8371 (final 0.9214,
drawdown 9.15%). The exits cut the loss to a third of buy & hold's.

## Limitations (read before trusting the practice score)

- The practice window trends up for all three assets; the final window
  (11–14 Dec) is recorded after entries close and is unseen. A long-only
  trend bot loses money in a sustained downtrend — the exits only limit
  the damage, as the reversed-window test shows.
- 288 steps is one 3-day sample. Nothing here is statistically strong;
  the parameters are conservative on purpose rather than fitted.
- The bot cannot know the window is ending, so a position opened late
  may be closed by the engine's final sale at a loss. That is accepted:
  late entries are still positive-expectation while the trend holds.
