"""Dip-bounce trader for the make.fun btc-race-24h-20261130-0200 bounty.

Long-only cbBTC/USDC on 1-minute bars, protocol agent-fun/bars-replay/v1.
Standard library only, one file, no clock, no environment, no files, no
unseeded randomness: two runs on the same data answer byte for byte alike.

Idea (chosen after testing on the dev window plus three earlier 24h windows):
1-minute BTC is close to a random walk with a slight intraday mean reversion
after sharp drops. Buying strength loses money here; buying a sharp 15-minute
dip and banking the bounce wins. So the bot waits, buys only a dip of at
least 50 bps over 15 minutes while the 60-minute return is no worse than
-50 bps, then sells at +80 bps over its cost, or after 240 bars, whichever
comes first. A full-size ($1,000) round trip costs about 40 bps at the dev
window's pool depth, so the +80 bps target clears costs with room to spare,
and the 240-bar cap recycles capital instead of riding a bounce back down.

Risk controls: a daily kill-switch sells the position and stops new trades
once equity falls 100 bps below the $1,000 start (worst day seen in testing
was -1.2%); a 5-bar cooldown after every sell keeps it from re-buying the
same dip twice; and if no order has filled by bar 1200 the bot buys a small
$200 position on the loosest terms, so the race guardrail (at least one
own fill) is met even on a flat day.
"""

import json
import sys

PROTOCOL = "agent-fun/bars-replay/v1"

# Strategy parameters (basis points and bars; see the module docstring).
DIP_BPS = 50            # 15-minute drop that triggers a buy
DIP_60_MIN_BPS = -50    # 60-minute return must be no worse than this
BUY_SIZE_UNITS = 1000 * 1000 * 1000   # $1,000 in micro-USDC
TAKE_PROFIT_BPS = 80    # sell once the position gains this much over cost
MAX_HOLD_BARS = 240     # sell after this many bars held, at the latest
COOLDOWN_BARS = 5       # bars to wait after a sell before buying again
KILL_BPS = 100          # stop trading once equity is this far below start
NET_BAR = 1200          # safety-net buy if nothing has filled by this bar
NET_SIZE_UNITS = 200 * 1000 * 1000    # $200 in micro-USDC
LAST_SEQ = 1439         # the window is always 1440 bars, seqs 0..1439
BUY_SLIPPAGE_BPS = 300
NET_SLIPPAGE_BPS = 500
MIN_NOTIONAL_UNITS = 1000 * 1000      # $1, the harness minimum


def ret_bps(closes, bars_back):
    """Return over the last bars_back closes, in basis points (int math)."""
    if len(closes) <= bars_back:
        return None
    old = closes[-1 - bars_back]
    new = closes[-1]
    return (new - old) * 10000 // old


class Bot:
    def __init__(self, hello):
        self.symbol = hello["symbols"][0]["symbol"]
        scales = hello["symbols"][0]
        self.price_scale = scales["price_scale"]
        self.qty_scale = scales["qty_scale"]
        self.quote_scale = hello["capital"]["quote_scale"]
        self.start_cash = int(hello["capital"]["quote_units"])
        self.warmup_bars = hello.get("warmup_bars", 0)
        self.closes = []
        self.cash = self.start_cash
        self.qty = 0
        self.cost = 0
        self.held = 0
        self.cool = 0
        self.dead = False
        self.ever_filled = False
        self.next_id = 1

    def value(self, qty, price):
        """What qty is worth at price, in quote units (the protocol's value)."""
        return qty * price * 10 ** self.quote_scale // 10 ** (self.qty_scale + self.price_scale)

    def _order_id(self):
        cid = "o%d" % self.next_id
        self.next_id += 1
        return cid

    def _buy(self, amount, slippage_bps):
        return {
            "side": "buy",
            "client_id": self._order_id(),
            "symbol": self.symbol,
            "notional_quote_units": str(amount),
            "max_slippage_bps": slippage_bps,
        }

    def _sell_all(self, slippage_bps):
        return {
            "side": "sell",
            "client_id": self._order_id(),
            "symbol": self.symbol,
            "qty": str(self.qty),
            "max_slippage_bps": slippage_bps,
        }

    def on_batch(self, batch):
        seq = batch["seq"]
        # Fold the batch in: the bar (if this minute has one), the fills of
        # the orders decided on the previous batch, and the account.
        bar = None
        for b in batch["bars"]:
            if b["symbol"] == self.symbol:
                bar = b
                break
        if bar is not None:
            self.closes.append(int(bar["c"]))
        for fill in batch["fills"]:
            if fill["status"] == "filled" and not fill["client_id"].startswith("_"):
                self.ever_filled = True
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.qty = 0
        self.cost = 0
        for pos in account["positions"]:
            if pos["symbol"] == self.symbol:
                self.qty = int(pos["qty"])
                self.cost = int(pos["cost_quote_units"])

        if seq < self.warmup_bars or bar is None or not self.closes:
            return []
        close = self.closes[-1]

        # Daily kill-switch: equity this far below the start ends trading.
        equity = self.cash + self.value(self.qty, close)
        if equity <= self.start_cash - KILL_BPS * self.start_cash // 10000:
            self.dead = True

        if self.qty > 0:
            self.held += 1
            value_now = self.value(self.qty, close)
            gain_bps = (value_now - self.cost) * 10000 // self.cost if self.cost else 0
            if gain_bps >= TAKE_PROFIT_BPS or self.held >= MAX_HOLD_BARS or self.dead:
                self.held = 0
                self.cool = COOLDOWN_BARS
                return [self._sell_all(BUY_SLIPPAGE_BPS)]
            return []

        if self.dead:
            return []
        if self.cool > 0:
            self.cool -= 1
            return []

        # Safety net: guarantee at least one own fill for the guardrail.
        # An order decided on the last batch could never fill (after_end),
        # so the net stops one batch before the end.
        if (NET_BAR <= seq < LAST_SEQ and not self.ever_filled
                and self.cash >= NET_SIZE_UNITS):
            return [self._buy(NET_SIZE_UNITS, NET_SLIPPAGE_BPS)]

        r15 = ret_bps(self.closes, 15)
        r60 = ret_bps(self.closes, 60)
        if r15 is None:
            return []
        if r15 <= -DIP_BPS and (r60 is None or r60 >= DIP_60_MIN_BPS):
            amount = self.cash if self.cash < BUY_SIZE_UNITS else BUY_SIZE_UNITS
            if amount < MIN_NOTIONAL_UNITS:
                return []
            self.held = 0
            return [self._buy(amount, BUY_SLIPPAGE_BPS)]
        return []


def main():
    bot = None
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            raise SystemExit("input ended before done")
        line = raw.decode("utf-8").strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            if msg.get("protocol") != PROTOCOL:
                raise SystemExit("unexpected protocol: %r" % (msg.get("protocol"),))
            bot = Bot(msg)
        elif kind == "batch":
            if bot is None:
                raise SystemExit("batch before hello")
            orders = bot.on_batch(msg)
            out.write(json.dumps(
                {"type": "reply", "seq": msg["seq"], "orders": orders},
                separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            if bot is None:
                raise SystemExit("done before hello")
            return 0
        else:
            raise SystemExit("unknown message type: %r" % (kind,))
    return 0


if __name__ == "__main__":
    sys.exit(main())
