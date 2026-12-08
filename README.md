# BTC Ledger r4 — Broad Rally Rider II

[![BTC Ledger](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kriptmwan/btc-ledger-20261208-r4/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kriptmwan/btc-ledger-20261208-r4/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A causal breadth trend rider for the make.fun **BTC Ledger: Trade 3 Assets,
Keep the Most BTC** competition. It starts with 1.0 BTC of paper money and
trades ETH, SOL and RAY against BTC on 15-minute candles; the score is final
BTC × (1 − worst drawdown).

## How it decides

- **Breadth entry gate:** an asset is bought only when it trends up (close
  above EMA(24), 8-step momentum above 0.6%, ADX(14) at least 16) *and* at
  least one other asset trends up too — unless its own momentum tops 3%.
  The flat first 216 steps of the practice window produce zero trades.
- **Rank-weighted sizes:** the two strongest assets by 8-step momentum get
  50% of total holdings each (full deployment).
- **Exits:** 5% trailing stop below the position's peak close (minimum hold
  4 steps) or an EMA(12) < EMA(48) cross.
- **Drawdown guard:** no new buys while total holdings sit more than 1.5%
  below their peak. No entries after step 270.
- The bot never sees its balance, so it mirrors its own ledger: orders
  fill at the next candle's open with the 0.3% fee, exactly as the engine
  does. Deterministic, standard library only.

## Measured (practice window, kit grade-local)

- **Local score 1.0634** (final 1.0882 BTC, worst drawdown 2.28%, 2 trades:
  SOL 50% + RAY 50% at step 227, held to the end), 0 rejected decisions,
  L1 regrade reproduced byte for byte.
- First half of the window alone: score 1.0000, zero trades.
- See [STRATEGY.md](STRATEGY.md) for the full note, including the honest
  limits of a causal design on this window.

## Run

```sh
python3 main.py < candles.jsonl
```

One JSON candle line in, one decision line out. See the kit's `RULES.txt`
for the wire protocol.
