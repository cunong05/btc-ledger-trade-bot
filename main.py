"""BTC Ledger bot — slow trend-following with drawdown discipline.

Reads 15-minute candles for ETH, SOL and RAY quoted in BTC (pBTC per unit)
as newline-delimited JSON on stdin, answers each line with exactly one
decision line on stdout, exits when stdin closes. Python 3 stdlib only, no
network, no files, no randomness, no floats: every price and amount is an
exact integer, so two runs on the same candles answer byte-identically.

Strategy (see STRATEGY.md for the full write-up)
-----------------------------------------------
The score is final BTC x (1 - worst drawdown), so the bot is long-only,
slow and picky: it only buys a clear multi-hour uptrend and it exits fast
when the trend breaks, because a deep drawdown taxes the whole score.

* Entry: an asset's 8-hour return (32 candles) is positive, its 16-hour
  return (64 candles) is positive, and its close sits above its 32-candle
  moving average. One buy of 30% of total holdings per asset, no
  pyramiding, no re-buy while a position is open.
* Exit: the whole position is sold when the 8-hour return turns below
  -3%, or the close falls 5% under the highest close since entry
  (trailing stop), or total holdings fall 5% under their running peak
  (portfolio circuit breaker). After a breaker trip the bot stays flat
  until holdings recover to within 1% of the peak, so it cannot re-buy
  into the same slide.
* After any exit the asset rests for 8 candles (2 hours) before it may
  be bought again, so a whipsaw cannot churn the book.
* The bot keeps its own ledger (1 BTC start, cash + positions, pending
  orders) because the harness never tells it a balance: a buy is only
  sent when the cash on hand, less the spend of buys still waiting to
  fill, covers it, and a new order is never sent for an asset that
  already has one waiting to fill.

Protocol (agent-fun/btc-ledger/v1)
----------------------------------
In:  {"asset":"ETH","t":<close ms>,"open":"...","high":"...","low":"...",
      "close":"...","volume":"0"}  (prices: integer strings, pBTC/unit)
Out: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
with N a whole number 20..100. An order fills at the open of the asset's
next candle with a 0.3% fee; an order decided on the last step, or whose
asset has no candle at the next step, never fills.
"""

import json
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
START_PBTC = PBTC
FEE_NUM = 9970          # keep 99.7% after the 0.3% fee
FEE_DEN = 10_000

# --- strategy parameters (basis points unless noted) -----------------------
WARMUP_CANDLES = 65     # need 64 closes behind the current one
MOM_FAST_LEN = 32       # 8 hours: entry momentum window
MOM_SLOW_LEN = 64       # 16 hours: trend-confirmation window
MA_LEN = 32             # 8 hours: moving-average window
BUY_FAST_MIN_BP = 0     # 8h return must be positive
BUY_SLOW_MIN_BP = 0     # 16h return must be positive
BUY_PCT = 30            # one tranche, % of total holdings
SELL_FAST_MAX_BP = -300  # exit when the 8h return falls under -3%
TRAIL_STOP_BP = 500     # exit 5% under the peak close since entry
BREAKER_BP = 500        # exit everything 5% under the equity peak
COOLDOWN_STEPS = 8      # 2 hours flat after an exit before re-buying

HOLD = {"action": "hold"}


def after_fee(amount):
    return amount * FEE_NUM // FEE_DEN


def value_pbtc(qty, price):
    """BTC value (pBTC) of qty pico-units at price pBTC per whole unit."""
    return qty * price // PBTC


class AssetState:
    """Per-asset closes, position and pending order."""

    __slots__ = ("closes", "qty", "pending", "peak_close", "cool_until")

    def __init__(self):
        self.closes = []        # closes, oldest first, capped
        self.qty = 0            # pico-units held (filled only)
        self.pending = None     # (side, t_decided, amount) or None
        self.peak_close = 0     # highest close since the position opened
        self.cool_until = -1    # step index before which no re-buy


class Bot:
    def __init__(self):
        self.cash = START_PBTC
        self.assets = {}
        self.latest_close = {}
        self.peak_equity = START_PBTC
        self.step = -1
        self.last_t = None
        # Set when the portfolio breaker fires; cleared only once equity
        # has climbed back to within 1% of its peak, so the bot does not
        # re-buy the moment it ticks above the -5% line in a falling market.
        self.breaker_armed = False

    def state(self, asset):
        st = self.assets.get(asset)
        if st is None:
            st = AssetState()
            self.assets[asset] = st
        return st

    def reserved_buy_spend(self):
        """Spend of buys still waiting to fill, across all assets."""
        total = 0
        for st in self.assets.values():
            if st.pending is not None and st.pending[0] == "buy":
                total += st.pending[2]
        return total

    def total_holdings(self):
        """E: cash plus every position at its latest close, no fee."""
        total = self.cash
        for asset, st in self.assets.items():
            if st.qty > 0:
                total += value_pbtc(st.qty, self.latest_close[asset])
        return total

    def apply_pending(self, st, candle):
        """Settle the asset's pending order if this candle is its fill.

        A fill happens at this candle's open when it is the very next
        step after the decision; a later candle means the order never
        filled (no candle at the next step) and nothing changes.
        """
        pending = st.pending
        if pending is None:
            return
        side, decided_t, amount = pending
        st.pending = None
        if candle["t"] != decided_t + STEP_MS:
            return
        if side == "buy":
            qty = after_fee(amount) * PBTC // candle["open"]
            if qty == 0:
                return  # rejected at the fill: no BTC moves
            self.cash -= amount
            st.qty += qty
            st.peak_close = candle["close"]
        else:  # sell
            self.cash += after_fee(value_pbtc(amount, candle["open"]))
            st.qty -= amount
            if st.qty == 0:
                st.peak_close = 0

    @staticmethod
    def momentum_bp(closes, back):
        """Return over `back` candles ending at the latest close, in bp."""
        return closes[-1] * 10_000 // closes[-1 - back] - 10_000

    def decide(self, candle):
        asset = candle["asset"]
        st = self.state(asset)

        if self.last_t != candle["t"]:
            self.last_t = candle["t"]
            self.step += 1

        self.apply_pending(st, candle)

        close = candle["close"]
        st.closes.append(close)
        if len(st.closes) > 96:
            st.closes.pop(0)
        self.latest_close[asset] = close

        if st.qty > 0 and close > st.peak_close:
            st.peak_close = close

        equity = self.total_holdings()
        if equity > self.peak_equity:
            self.peak_equity = equity

        breaker_hit = equity * 10_000 < self.peak_equity * (10_000 - BREAKER_BP)
        if breaker_hit:
            self.breaker_armed = True
        elif equity * 10_000 >= self.peak_equity * (10_000 - 100):
            self.breaker_armed = False

        if len(st.closes) < WARMUP_CANDLES or st.pending is not None:
            return HOLD

        closes = st.closes
        mom_fast = self.momentum_bp(closes, MOM_FAST_LEN)
        mom_slow = self.momentum_bp(closes, MOM_SLOW_LEN)
        ma = sum(closes[-MA_LEN:]) // MA_LEN

        if st.qty > 0:
            trail_hit = (st.peak_close > 0
                         and close * 10_000 < st.peak_close * (10_000 - TRAIL_STOP_BP))
            if breaker_hit or mom_fast < SELL_FAST_MAX_BP or trail_hit:
                st.pending = ("sell", candle["t"], st.qty)
                st.cool_until = self.step + COOLDOWN_STEPS
                return {"action": "sell", "pct": 100}
            return HOLD

        # Flat: only buy a confirmed uptrend, after any cooldown, and
        # only while the portfolio is not in (or recovering from) a
        # breaker drawdown.
        if self.step < st.cool_until or self.breaker_armed:
            return HOLD
        if (mom_fast > BUY_FAST_MIN_BP and mom_slow > BUY_SLOW_MIN_BP
                and close > ma):
            spend = equity * BUY_PCT // 100
            if spend <= self.cash - self.reserved_buy_spend():
                st.pending = ("buy", candle["t"], spend)
                return {"action": "buy", "pct": BUY_PCT}
        return HOLD


def parse_candle(line):
    """Parse one input line; return a dict with int prices, or None."""
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(c, dict):
        return None
    asset = c.get("asset")
    t = c.get("t")
    open_ = c.get("open")
    close = c.get("close")
    if not isinstance(asset, str) or type(t) is not int:
        return None
    if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
            and isinstance(close, str) and close.isascii() and close.isdigit()):
        return None
    if len(open_) > 20 or len(close) > 20:
        return None
    return {"asset": asset, "t": t,
            "open": int(open_), "close": int(close)}


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        candle = parse_candle(line)
        decision = bot.decide(candle) if candle is not None else HOLD
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


main()
