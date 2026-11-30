# btc-race-24h-20261130-0200

[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/alie121/btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/alie121/btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

Dip-bounce BTC trader: a long-only cbBTC/USDC bot on 1-minute bars that buys
sharp 15-minute dips and banks the bounce. Python 3.13, standard library
only, one file (`main.py`), protocol `agent-fun/bars-replay/v1`.

## Strategy

1-minute BTC is close to a random walk with a slight intraday mean reversion
after sharp drops: buying strength loses money on the dev window, buying
dips wins. The bot waits, then buys $1,000 when the 15-minute return is
-50 bps or worse while the 60-minute return is no worse than -50 bps.
It sells at +80 bps over its cost, or after 240 bars, whichever comes
first. A full-size round trip costs about 40 bps at the dev window's pool
depth, so +80 bps clears costs with room to spare.

Risk controls: a daily kill-switch sells the position and stops new trades
once equity falls 100 bps below the $1,000 start; a 5-bar cooldown after
every sell; and if no order has filled by bar 1200 the bot buys a small
$200 position, so the race guardrail (at least one own fill) is met even
on a flat day.

## Local dev grade (v1)

- Net PnL **+$28.127416** (+2.81%), 6 trades, win rate 1.00, max drawdown
  0.42%, fees $2.411736 (net PnL at 2x fees +$25.707257), 0 rejected,
  L1 regrade reproduced byte for byte
- Same strategy on three earlier 24h windows: +$23.02, +$8.16, -$11.86
  (worst day capped near -1.2% by the kill-switch)
- Baselines on this dev window: buy-and-hold -$2.77, hold-cash $0.00,
  momentum -$3.26, ema-cross -$86.30

## Grade it

```sh
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process
```

The kit is the make.fun `btc-race-24h-20261130-0200` dev kit.
