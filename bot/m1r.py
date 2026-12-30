"""Model 1 research engine (fast, parameterised). Long only.

gen(D, tf, K, entry, start, end, max_exp) returns one row per outer-high breakout with
the trade result (if any) and features used for later filters. Settings that only
skip trades (retest delay, minimum risk, session, trend) are applied afterwards on the
table, because skipping one trade doesn't change any other trade.

Rules (v3 baseline):
- Outer high: zigzag pivot high, confirmed once price falls K x ATR(14) from it; usable
  only after confirmation.
- Breakout: a candle closes above a confirmed, unbroken outer high (most recent one if
  several break together).
- FVG: bullish 3-candle gap formed from the lowest point after the high up to the candle
  after the breakout; bottom below the broken high; untapped up to the breakout.
  Choice: 'deep' = lowest bottom (default), 'last' = most recent, 'big' = largest.
- Entry: 'top' = limit at box top; 'ce' = limit at the box midpoint.
  Search window starts after the later of the breakout candle and the FVG's 3rd candle.
- Stop: box bottom less 0.02%. Lot 1 at 1R, lot 2 at 2R. Exits simulated on 1-minute data.
"""
import heapq
import numpy as np
import pandas as pd
import engine as E


def candles(D, tf):
    k = D.ts.floor(tf).asi8
    st = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
    en = np.r_[st[1:] - 1, D.n - 1]
    H = np.maximum.reduceat(D.h, st); L = np.minimum.reduceat(D.l, st)
    O = D.o[st]; C = D.c[en]
    pc = np.r_[C[0], C[:-1]]
    tr = np.maximum(H - L, np.maximum(abs(H - pc), abs(L - pc)))
    atr = pd.Series(tr).rolling(14, min_periods=1).mean().values
    return dict(st=st, en=en, o=O, h=H, l=L, c=C, atr=atr)


def zigzag(H, L, atr, K, a, b):
    """Outer highs and lows: (idx, price, confirmed_at)."""
    highs, lows = [], []
    up, ext, ei = True, H[a], a
    for i in range(a + 1, b):
        thr = K * atr[i]
        if up:
            if H[i] > ext:
                ext, ei = H[i], i
            elif L[i] <= ext - thr:
                highs.append((ei, ext, i)); up, ext, ei = False, L[i], i
        else:
            if L[i] < ext:
                ext, ei = L[i], i
            elif H[i] >= ext + thr:
                lows.append((ei, ext, i)); up, ext, ei = True, H[i], i
    return highs, lows


def htf_trend(D, tf, n):
    """For each 1-min index: was the last COMPLETED tf candle's close above its EMA(n)?"""
    c = candles(D, tf)
    ema = pd.Series(c["c"]).ewm(span=n, adjust=False).mean().values
    above = c["c"] > ema
    cid = np.repeat(np.arange(len(c["st"])), c["en"] - c["st"] + 1)
    prev = cid - 1
    out = np.where(prev >= 0, above[np.maximum(prev, 0)], False)
    return out


def gen(D, tf, K, entry="top", start="2021-01-01", end="2023-12-31", max_exp=96, choose="deep",
        trend=None):
    c = candles(D, tf)
    st, en, H, L, C, atr = c["st"], c["en"], c["h"], c["l"], c["c"], c["atr"]
    n = len(st)
    gd = D.gday[st]
    i0 = int(np.searchsorted(gd, pd.Timestamp(start)))
    i1 = int(np.searchsorted(gd, pd.Timestamp(end), side="right"))
    a = max(i0 - 2000, 15)
    highs, lows = zigzag(H, L, atr, K, a, min(i1 + 5, n))
    isf = np.zeros(n, bool); isf[2:] = H[:-2] < L[2:]
    # activate highs at confirmation+1; heap by price
    by_conf = {}
    for s, p, cf in highs:
        by_conf.setdefault(cf + 1, []).append((s, p, cf))
    heap = []
    rows = []
    lows_idx = np.array([x[0] for x in lows]) if lows else np.array([], int)
    lows_cf = np.array([x[2] for x in lows]) if lows else np.array([], int)
    for kk in range(a, i1):
        for h in by_conf.get(kk, ()):
            heapq.heappush(heap, (h[1], h[0], h[2]))
        if not heap or C[kk] <= heap[0][0]:
            continue
        broken = []
        while heap and heap[0][0] < C[kk]:
            broken.append(heapq.heappop(heap))
        if kk < i0:
            continue
        lvl, s, cf = max(broken, key=lambda x: x[1])
        leg = s + int(np.argmin(L[s:kk + 1]))
        # BOS feature: did the fall from the high break the last confirmed outer low before it?
        j = np.searchsorted(lows_idx, s) - 1
        prior_low = lows[j][1] if j >= 0 else np.nan
        bos = bool(L[leg] < prior_low) if j >= 0 else False
        rec = dict(tf=tf, K=K, lvl_i=s, level=lvl, brk_i=kk, break_close=C[kk], leg_low=L[leg],
                   swing=lvl - L[leg], atr=atr[kk], bos=bos, n_broken=len(broken),
                   brk_min=int(en[kk]))
        hi = min(kk + 2, n)
        cand = [i for i in range(leg + 2, hi) if isf[i] and H[i - 2] < lvl]
        if cand:
            lo_after = [L[i + 1:kk + 1].min() if i + 1 <= kk else np.inf for i in cand]
            cand = [i for i, m in zip(cand, lo_after) if m > L[i]]
        if not cand:
            rec["result"] = "nofvg"; rows.append(rec); continue
        if choose == "deep":
            fv = min(cand, key=lambda i: H[i - 2])
        elif choose == "last":
            fv = max(cand)
        else:
            fv = max(cand, key=lambda i: L[i] - H[i - 2])
        bot, top = H[fv - 2], L[fv]
        lim = top if entry == "top" else (top + bot) / 2
        stop = bot * (1 - E.STOP_BUFFER)
        sc = max(kk, fv)
        if sc + 1 >= n:
            rec["result"] = "end"; rows.append(rec); continue
        w0 = en[sc] + 1; w1 = en[min(sc + max_exp, n - 1)]
        rec.update(box_bot=bot, box_top=top, box=top - bot, n_fvgs=len(cand), fvg_i=fv,
                   straddle=bool(top > lvl), risk_plan=lim - stop)
        touch = E.first_true(lambda x, y: D.l[x:y] <= lim, w0, w1)
        if touch < 0:
            rec["result"] = "noretest"; rows.append(rec); continue
        rec["retest_c"] = int(np.searchsorted(en, touch) - sc)   # candles after setup ready
        ent = min(lim, D.o[touch]); R = ent - stop
        if R <= 0:
            rec["result"] = "gap"; rows.append(rec); continue
        ex = E.simulate_exits(D, touch, ent, stop, ent + R, ent + 2 * R, touch + 1)
        t = E.finish(D, dict(entry=ent, R=R, ex=ex))
        rec.update(result="trade", entry_min=int(touch), entry=ent, stop=stop, risk=R,
                   cost_lot=E.COST_RT * ent, outcome=t["outcome"], R_gross=t["R_gross"],
                   R_net=t["R_net"], usd_net=t["pnl_usd_net"],
                   exit_min=int(max(t["exit1_i"], t["exit2_i"])))
        rows.append(rec)
    df = pd.DataFrame(rows)
    if len(df) and "entry_min" in df:
        m = df.entry_min.notna()
        df.loc[m, "entry_time"] = D.t[df.loc[m, "entry_min"].astype(int)]
        df.loc[m, "ny_hour"] = pd.DatetimeIndex(df.loc[m, "entry_time"]).hour
        df.loc[m, "year"] = pd.DatetimeIndex(df.loc[m, "entry_time"]).year
        df["break_time"] = D.t[df.brk_min.astype(int)]
        if trend is not None:
            for name, arr in trend.items():
                df.loc[m, name] = arr[df.loc[m, "entry_min"].astype(int)]
    return df
