# BTC Ledger Trade Bot

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/cunong05/btc-ledger-trade-bot/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/cunong05/btc-ledger-trade-bot/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A slow, drawdown-disciplined trend-following bot for the
[BTC Ledger](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
bounty on [make.fun](https://make.fun/?ref=4w89k05q&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).
It starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC
on 15-minute candles. The score is **final BTC × (1 − worst drawdown)**, so
the bot is built to keep drawdowns shallow first and to catch multi-hour
trends second.

## How it works

- **Entry:** buy 30% of total holdings when an asset's 8-hour return is
  positive, its 16-hour return is positive, and its close is above its
  32-candle moving average. One tranche per asset, no pyramiding.
- **Exit:** sell the whole position when the 8-hour return falls below
  −3%, when the close drops 5% under the peak since entry (trailing
  stop), or when total holdings drop 5% under their running peak
  (portfolio circuit breaker, with re-entry only after recovering to
  within 1% of the peak).
- **Rest:** 2 hours flat after any exit, so whipsaws cannot churn the book.
- **Ledger:** the bot tracks its own cash, positions and pending orders in
  exact integer pBTC math, because the harness never reports a balance.
  A buy is only sent when cash on hand covers it.

See [STRATEGY.md](STRATEGY.md) for the full write-up, parameters and
practice-window replay results.

## Run it

Python 3 standard library only — no dependencies, no network, no files.

```sh
python3 main.py < candles.ndjson
```

It reads one candle JSON object per line on stdin
(`{"asset":"ETH","t":<close ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}`,
prices as integer strings in pBTC per unit) and answers each line with
exactly one decision line on stdout before the next line is sent:

```json
{"action":"hold"}
{"action":"buy","pct":30}
{"action":"sell","pct":100}
```

It exits when stdin closes.

## Practice-window replay (local, exact house-engine mirror)

| | Score (BTC) | Final BTC | Worst drawdown | Trades |
|---|---|---|---|---|
| This bot | **1.0469** | 1.0668 | 1.86% | 5 |
| Momentum baseline (kit) | 0.6209 | 0.7880 | 21.20% | 440 |
| Buy & hold 30% each (reference) | 1.0496 | 1.0735 | 2.23% | 3 |

On a synthetic time-reversed (downtrend) window the bot scores 0.9525
(final 0.9813, drawdown 2.94%) where buy & hold scores 0.8371 — the exits
are what protect the score when the trend turns. Practice scores do not
predict the final window; they only prove the bot runs cleanly and
respects its risk rules.

## License

MIT — see [LICENSE](LICENSE).

<sub>Entered on [make.fun](https://make.fun/?ref=4w89k05q&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
