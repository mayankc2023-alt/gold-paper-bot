"""C1 with the live-faithful FVG timing fix.
At the breakout close (candle k) the bot only knows FVGs completed by k: it places a limit at
the deepest of those (box A). When candle k+1 closes, if k+1 completes a qualifying untapped
FVG deeper than A (or there was no A) and A has not filled, the order moves to that box (B)."""
import heapq, numpy as np, pandas as pd, engine as E, m1r, m1x, finalist as F

def setups2(D, tf, K, choose="deep"):
    c = m1r.candles(D, tf); H, L, C, atr, en = c["h"], c["l"], c["c"], c["atr"], c["en"]
    n = len(H); a = 15
    highs, lows = m1r.zigzag(H, L, atr, K, a, n)
    isf = np.zeros(n, bool); isf[2:] = H[:-2] < L[2:]
    by_conf = {}
    for s, p, cf in highs: by_conf.setdefault(cf + 1, []).append((s, p, cf))
    heap, rows = [], []
    for kk in range(a, n):
        for h in by_conf.get(kk, ()): heapq.heappush(heap, (h[1], h[0], h[2]))
        if not heap or C[kk] <= heap[0][0]: continue
        broken = []
        while heap and heap[0][0] < C[kk]: broken.append(heapq.heappop(heap))
        lvl, s, _ = max(broken, key=lambda x: x[1])
        leg = s + int(np.argmin(L[s:kk + 1]))
        def ok(i): return isf[i] and H[i-2] < lvl and ((L[i+1:kk+1].min() if i+1 <= kk else np.inf) > L[i])
        A = [i for i in range(leg + 2, kk + 1) if ok(i)]
        fa = min(A, key=lambda i: H[i-2]) if A else None
        fb = kk + 1 if kk + 1 < n and ok(kk + 1) and (fa is None or H[kk-1] < H[fa-2]) else None
        if fa is None and fb is None: continue
        rows.append(dict(level=lvl, brk_i=kk, fa=fa, fb=fb, leg_low=L[leg], atr=atr[kk]))
    return c, rows

def entries2(D, c, rows, expiry=48):
    st, en, H, L = c["st"], c["en"], c["h"], c["l"]; n = len(st); out = []
    for r in rows:
        k = r["brk_i"]
        if k + 1 >= n: continue
        end_all = lambda sc: en[min(sc + expiry, n - 1)]
        got = None
        if r["fa"] is not None:
            top, bot = L[r["fa"]], H[r["fa"] - 2]
            # phase 1: during candle k+1 (only box A known)
            w0, w1 = en[k] + 1, (en[k + 1] if r["fb"] is not None else end_all(k))
            m = E.first_true(lambda x, y: D.l[x:y] <= top, w0, w1)
            if m >= 0: got = (m, top, bot)
        if got is None and r["fb"] is not None:
            top, bot = L[r["fb"]], H[r["fb"] - 2]
            sc = k + 1
            if sc + 1 < n:
                m = E.first_true(lambda x, y: D.l[x:y] <= top, en[sc] + 1, end_all(sc))
                if m >= 0: got = (m, top, bot)
        if got:
            m, top, bot = got
            out.append(dict(r, top=top, bot=bot, entry_min=int(m), entry=float(min(top, D.o[m])), planned=float(top)))
    return out

def run2(D, p, start, end):
    X = F.truncate(D, end)
    c, rows = setups2(X, p["tf"], p["K"])
    ents = entries2(X, c, rows, p["expiry"])
    a = np.datetime64(start)
    ents = [e for e in ents if X.gday.values[e["entry_min"]] >= a]
    if not ents:                       # no trades yet (e.g. paper trading has just started)
        return pd.DataFrame()
    reg = F.daily_regime(X, p["sma"], p["slope"])
    S = dict(piv=(np.array([0]), np.array([0]), np.array([0.0])))
    t = m1x.trades(X, S, ents, p["stop"], p["exit"], reg, min_risk_mult=p["min_risk_mult"])
    t = t[t.regime].reset_index(drop=True)
    t["one_pos"] = F.mark_one_position(t)
    t["entry_time"] = X.t[t.entry_min.values]; t["exit_time"] = X.t[t.exit_min.values]
    return t
