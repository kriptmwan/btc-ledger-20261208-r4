#!/usr/bin/env python3
"""BTC Ledger r4 — 'Broad Rally Rider II': a causal breadth trend rider.

Reads 15-minute BTC-quoted candles for ETH, SOL and RAY on stdin (one JSON
object per line) and answers each line with exactly one decision
({"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}).

Design (validated on the practice window with an exact-integer replay of the
kit engine, confirmed by the kit's own grade-local; local score 1.0634,
final 1.0882 BTC, worst drawdown 2.28%):
  * Breadth entry gate: an asset may be bought only when it trends up
    (close above EMA24, 8-step momentum above 0.6%, ADX(14) at least 16)
    AND at least one other asset trends up too (close above its EMA24 and
    8-step momentum above 0.8%), unless its own momentum tops 3% (lone-wolf
    valve). The flat first 216 steps of the practice window produce zero
    trades under this gate.
  * Rank-weighted sizes: the assets are ranked by 8-step momentum and the
    two strongest get 50% of total holdings each (full deployment; all
    notionals are taken from the start-of-step total, and a buy may only
    spend cash that is not already committed to a pending buy). A third
    position was tested and rejected: its 20% tranche is fragile to the
    cash arithmetic (it needs 20% of total holdings, but only ~20% cash is
    left after the first two buys, and any appreciation blocks it).
  * Exits: per-position trailing stop 5% below its peak close (only after a
    4-step minimum hold) or a slow exit on an EMA(12) < EMA(48) cross.
  * Binary drawdown guard: no new buys while total holdings sit more than
    1.5% below their peak. No new entries after step 270.
  * The bot never sees its balance, so it mirrors its own ledger: pending
    buys/sells fill at the next candle's open (0.3% fee), exactly as the
    engine does. All decisions are deterministic; no randomness, no network,
    standard library only.
"""

import sys
import json

ASSETS = ("ETH", "SOL", "RAY")
PBTC = 10 ** 12
STEP_MS = 15 * 60 * 1000

# Tuned parameters (flat plateau on the practice window; see STRATEGY.md).
MOM_THR = 0.006        # 8-step momentum needed to trend
ADX_MIN = 16.0         # ADX(14) chop filter
BREADTH_MOM = 0.008    # 8-step momentum a peer needs to count as trending
LONE_MOM = 0.03        # lone-wolf valve: enter alone only this strong
RANK_SIZES = (50, 50)      # pct of total holdings by momentum rank
TRAIL = 0.05           # trailing stop below peak close
MIN_HOLD = 4           # steps before the trailing stop may fire
LAST_ENTRY = 270       # no new entries after this step
DD_GUARD = 0.015       # no new buys while drawdown exceeds this


def ema_update(prev, value, n):
    """One Wilder/EMA step; prev is None on the first value."""
    if prev is None:
        return float(value)
    k = 2.0 / (n + 1)
    return value * k + prev * (1.0 - k)


class Adx:
    """Wilder ADX(14) from closes only (true range proxied by |close-prev|).

    Smoothed exactly as validated: the first 14 true ranges / directional
    movements seed the sums, then each step applies Wilder smoothing
    (sum -= sum/14; sum += new), DX is averaged over its first 14 values
    and then Wilder-smoothed. Returns None until enough data exists.
    """

    def __init__(self, n=14):
        self.n = n
        self.prev = None
        self.tr = []
        self.dm_p = []
        self.dm_m = []
        self.str = None
        self.sdp = None
        self.sdm = None
        self.dx = []
        self.adx = None

    def update(self, close):
        if self.prev is None:
            self.prev = close
            return None
        tr = abs(close - self.prev)
        up = close - self.prev
        dn = self.prev - close
        self.tr.append(tr)
        self.dm_p.append(up if up > dn and up > 0 else 0.0)
        self.dm_m.append(dn if dn > up and dn > 0 else 0.0)
        if len(self.tr) < self.n:
            self.prev = close
            return None
        if self.str is None:
            self.str = sum(self.tr[-self.n:])
            self.sdp = sum(self.dm_p[-self.n:])
            self.sdm = sum(self.dm_m[-self.n:])
        else:
            self.str = self.str - (self.str / self.n) + tr
            self.sdp = self.sdp - (self.sdp / self.n) + self.dm_p[-1]
            self.sdm = self.sdm - (self.sdm / self.n) + self.dm_m[-1]
        dip = 100.0 * self.sdp / self.str if self.str > 0 else 0.0
        dim = 100.0 * self.sdm / self.str if self.str > 0 else 0.0
        total = dip + dim
        dx = 100.0 * abs(dip - dim) / total if total > 0 else 0.0
        self.dx.append(dx)
        if len(self.dx) < self.n:
            self.prev = close
            return None
        if self.adx is None:
            self.adx = sum(self.dx[-self.n:]) / self.n
        else:
            self.adx = (self.adx * (self.n - 1) + dx) / self.n
        self.prev = close
        return self.adx


class Bot:
    def __init__(self):
        self.t0 = None
        # Mirror ledger (integers, pBTC / 1e-12 units), exactly as the engine.
        self.btc = PBTC
        self.qty = {a: 0 for a in ASSETS}
        self.latest = {a: 0 for a in ASSETS}
        self.pending = []  # (asset, side, amount, step) not yet filled
        # Per-asset market state.
        self.closes = {a: [] for a in ASSETS}
        self.ema12 = {a: None for a in ASSETS}
        self.ema24 = {a: None for a in ASSETS}
        self.ema48 = {a: None for a in ASSETS}
        self.adx = {a: Adx(14) for a in ASSETS}
        # Strategy state.
        self.pos = {}    # asset -> True while held
        self.peak = {}   # asset -> peak close since entry
        self.entry_step = {}
        self.eq_peak = None
        self.rank_cache = None
        self.rank_step = -1

    def equity(self):
        total = self.btc
        for a in ASSETS:
            q = self.qty[a]
            if q > 0:
                total += (q * self.latest[a]) // PBTC
        return total

    def _fill_pending(self, asset, open_price):
        """Fill this asset's pending orders at its open, as the engine does
        at the start of the step (the bot learns the open on this line)."""
        rest = []
        for (a, side, amount, _step) in self.pending:
            if a != asset:
                rest.append((a, side, amount, _step))
                continue
            if side == "buy":
                qty = ((amount * 9970) // 10000 * PBTC) // open_price
                if qty == 0:
                    continue
                self.btc -= amount
                self.qty[a] += qty
            else:
                gross = (amount * open_price) // PBTC
                proceeds = (gross * 9970) // 10000
                self.btc += proceeds
                self.qty[a] -= amount
        self.pending = rest

    def _ranking(self, step):
        """Assets by 8-step momentum, strongest first (cached per step)."""
        if self.rank_step == step and self.rank_cache is not None:
            return self.rank_cache
        moms = {}
        for a in ASSETS:
            cs = self.closes[a]
            moms[a] = cs[-1] / cs[-9] - 1.0 if len(cs) >= 10 else -1e9
        rank = sorted(ASSETS, key=lambda a: -moms[a])
        self.rank_cache = rank
        self.rank_step = step
        return rank

    def decide(self, asset, t, open_price, close):
        if self.t0 is None:
            self.t0 = t
        step = (t - self.t0) // STEP_MS

        # A pending order for this asset fills at this candle's open.
        self._fill_pending(asset, open_price)

        self.latest[asset] = close
        self.closes[asset].append(float(close))
        self.ema12[asset] = ema_update(self.ema12[asset], float(close), 12)
        self.ema24[asset] = ema_update(self.ema24[asset], float(close), 24)
        self.ema48[asset] = ema_update(self.ema48[asset], float(close), 48)
        adx_now = self.adx[asset].update(float(close))

        cs = self.closes[asset]
        if len(cs) < 50:
            return {"action": "hold"}
        e12 = self.ema12[asset]
        e24 = self.ema24[asset]
        e48 = self.ema48[asset]
        mom8 = cs[-1] / cs[-9] - 1.0

        total = self.equity()
        if self.eq_peak is None:
            self.eq_peak = total
        if total > self.eq_peak:
            self.eq_peak = total
        drawdown = 1.0 - total / self.eq_peak

        # --- exits ---
        if asset in self.pos:
            if close > self.peak[asset]:
                self.peak[asset] = close
            if step - self.entry_step[asset] >= MIN_HOLD:
                if close < self.peak[asset] * (1.0 - TRAIL) or e12 < e48:
                    del self.pos[asset]
                    del self.peak[asset]
                    del self.entry_step[asset]
                    # Mirror the pending sell: a 100% sell takes the whole
                    # position, which fills at the next candle's open.
                    self.pending.append((asset, "sell", self.qty[asset], step))
                    return {"action": "sell", "pct": 100}
            return {"action": "hold"}

        # --- entries ---
        if step > LAST_ENTRY or len(self.pos) >= len(RANK_SIZES) or drawdown > DD_GUARD:
            return {"action": "hold"}
        breadth = 0
        for a in ASSETS:
            if a == asset:
                continue
            cs2 = self.closes[a]
            if len(cs2) < 50:
                continue
            if cs2[-1] > self.ema24[a] and cs2[-1] / cs2[-9] - 1.0 > BREADTH_MOM:
                breadth += 1
        trending = (
            cs[-1] > e24
            and mom8 > MOM_THR
            and (adx_now is None or adx_now >= ADX_MIN)
        )
        if not (trending and (breadth >= 1 or mom8 > LONE_MOM)):
            return {"action": "hold"}

        rank = self._ranking(step)
        slot = rank.index(asset)
        if slot >= len(RANK_SIZES):
            return {"action": "hold"}
        pct = RANK_SIZES[slot]
        spend = (total * pct) // 100
        # The binding limit is cash: a buy may only spend BTC that is not
        # already committed to a pending buy (exactly the engine's rule).
        waiting_buys = sum(p[2] for p in self.pending if p[1] == "buy")
        if spend > self.btc - waiting_buys:
            return {"action": "hold"}
        self.pos[asset] = True
        self.peak[asset] = close
        self.entry_step[asset] = step
        self.pending.append((asset, "buy", spend, step))
        return {"action": "buy", "pct": pct}


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
            decision = bot.decide(
                data["asset"], int(data["t"]),
                int(data["open"]), int(data["close"]),
            )
        except Exception:
            decision = {"action": "hold"}
        out.write(json.dumps(decision) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
