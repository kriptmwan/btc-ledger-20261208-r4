# BTC Ledger r4 — Broad Rally Rider II: strategy note

## Idea

A causal breadth trend rider. The practice window (1–4 Dec 2026) is flat and
choppy for its first ~216 steps and then rallies broadly across all three
assets (ETH +9.5%, SOL +7.1%, RAY +9.9%, almost all of it in the last ~72
steps). Short-horizon momentum does not predict the next step (lag-1
autocorrelation of 15-minute returns is −0.13 / −0.16 / +0.08), and naive
rotation or mean-reversion loses to the 0.3%-per-trade fee. So the bot does
one thing: sit in cash through chop, deploy big when a broad rally is
confirmed, and ride it to the end with a wide trailing stop.

## Entry — the breadth gate

An asset is bought only when all of these hold:

- it trends up: close above EMA(24), 8-step momentum above 0.6%, ADX(14)
  at least 16 (the ADX uses closes only; the true range is proxied by
  |close − previous close|);
- breadth: at least one *other* asset also trends up (close above its
  EMA(24) and 8-step momentum above 0.8%), OR its own 8-step momentum
  exceeds 3% (lone-wolf valve for a single-asset breakout);
- total drawdown is at most 1.5% (binary guard — no new buys while deeper);
- step 270 or earlier (no entries into the final reversal).

The breadth gate is what keeps the flat first 216 steps at zero trades: a
single asset spiking alone in chop is not enough. Lowering the lone-wolf
valve to 1.5–2% was tested and destroys the score (chop trades flood in);
3% is the working value.

## Sizing — rank-weighted

The three assets are ranked by 8-step momentum at the decision step and the
two strongest get 50% of total holdings each (full deployment). Notionals
are taken from the start-of-step total, and a buy may only spend cash that
is not already committed to a pending buy. A third position was tested and
rejected: its 20% tranche is fragile to the cash arithmetic (it needs 20%
of total holdings, but only ~20% cash is left after the first two buys,
and any appreciation of the first two positions blocks it outright). The
bot never sees its balance, so it mirrors its own ledger: buys and sells
fill at the next candle's open with the 0.3% fee. A pyramid (adding a
second tranche on confirmation) was considered and rejected: it costs
another 0.6% round-trip and fires late, near the peak.

## Exits

- Trailing stop: 5% below the position's peak close. Tighter stops
  (2–3.5%) were tested and score worse — they sell into the mid-rally
  pullback and re-enter higher. The stop may only fire after a 4-step
  minimum hold, so entry noise cannot stop the bot out.
- Slow exit: EMA(12) crossing below EMA(48).
- At the end of the window every remaining position is sold by the engine
  at its latest close, as the rules require.

## What the numbers say (practice window, exact-integer replay)

- Local score **1.0634** (final 1.0882 BTC, worst drawdown 2.28%, 2 trades:
  SOL 50% at step 227, RAY 50% at step 227).
- First half of the window alone: score 1.0000, zero trades.
- The parameter neighbourhood is flat (sizes 50/50, 55/45 and 60/40,
  momentum 0.5–0.8%, ADX 16–17, trail 4–6% all score 1.0628–1.0634), so the
  design is a plateau, not a tuned peak. A lower-exposure variant
  (40/35/20 across three assets) scores 1.0572 at a 1.95% drawdown.
- Worst drawdown is the broad pullback at steps 250–254 (equity peaks
  near 1.08, then dips 2.28%). No causal exit avoids it without giving
  back more in fees and re-entry, so the design accepts it; the score
  already prices the drawdown in (score = final × (1 − drawdown)).
- Honest limit: the rally itself only offers about +9% on ~90% exposure,
  so a causal design cannot reach much past ~1.06 on this window. The
  leaderboard's 1.43 top entries are in-sample DP schedules (hard-coded
  step-index trades optimised on the practice window); they cannot transfer
  to the unseen final window and were deliberately not copied. This bot is
  built to work on unseen data: it adapts to whichever asset leads (rank
  weighting), holds through noise (wide trail, minimum hold), and refuses
  to buy into chop (breadth + ADX + drawdown guard).

## Determinism

Pure float arithmetic on the candles in arrival order, no randomness, no
clock, no network. The two grading executions therefore agree on every
line. Standard library only.
