"""Model 1 round-2 engine (structural variants). Long only, DESIGN PERIOD ONLY by default.

Pipeline: load() (data truncated at END so nothing later can be seen) -> setups(tf)
-> entries(setups, mode) -> trades(entries, stop, exit) -> random_bench().
Setup detection is copied from m1r.gen (checked: E0/S1/X1 reproduces it trade for trade).

Entry:  E0 limit at box top | E1 chart-TF close above top after first touch
        E2 buy stop above the high of the touch candle (armed once that candle closes)
Stop:   S1 box bottom -0.02% | S2 breakout-leg low -0.02%
Exit:   X1 1R/2R | X2 1R/3R | X3 1R/2R, lot-2 stop to entry after lot 1 | X4 1R + zigzag-low trail | X5 1R/4R
"""
import heapq
import numpy as np
import pandas as pd
import numba as nb
import engine as E
import m1r
from score import net_r, score

START, END = "2021-01-01", "2023-12-31"
COSTS = (0.0003, 0.0006, 0.0010)
XID = {"X1": 1, "X2": 2, "X3": 3, "X4": 4, "X5": 5}


def load(end=END):
    D = E.Data()
    n = int(np.searchsorted(D.gday.values, np.datetime64(end), side="right"))
    for a in ("t", "o", "h", "l", "c"):
        setattr(D, a, getattr(D, a)[:n].copy())
    D.ts, D.gday, D.n = D.ts[:n], D.gday[:n], n
    D.keys = {k: v[:n] for k, v in D.keys.items()}
    D._candles = {}
    day = D.gday.asi8
    D.day_st = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    D.day_en = np.r_[D.day_st[1:] - 1, n - 1]
    D.di = np.repeat(np.arange(len(D.day_st)), D.day_en - D.day_st + 1)
    return D


def regime_by_minute(D):
    """Daily uptrend known at each minute: last COMPLETED gold day's close > SMA50 and
    SMA50 higher than 10 days earlier."""
    close = pd.Series(D.c[D.day_en])
    sma = close.rolling(50).mean()
    up = ((close > sma) & (sma > sma.shift(10))).values
    prev = D.di - 1
    return np.where(prev >= 0, up[np.maximum(prev, 0)], False)


def setups(D, tf, K=3, start=START, end=END, choose="deep"):
    """One row per outer-high breakout that has a valid FVG (same rules as m1r.gen)."""
    c = m1r.candles(D, tf)
    H, L, C, atr, en = c["h"], c["l"], c["c"], c["atr"], c["en"]
    n = len(H)
    gd = D.gday[c["st"]]
    i0 = int(np.searchsorted(gd, pd.Timestamp(start)))
    i1 = int(np.searchsorted(gd, pd.Timestamp(end), side="right"))
    a = max(i0 - 2000, 15)
    highs, lows = m1r.zigzag(H, L, atr, K, a, min(i1 + 5, n))
    isf = np.zeros(n, bool); isf[2:] = H[:-2] < L[2:]
    by_conf = {}
    for s, p, cf in highs:
        by_conf.setdefault(cf + 1, []).append((s, p, cf))
    heap, rows = [], []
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
        lvl, s, _ = max(broken, key=lambda x: x[1])
        leg = s + int(np.argmin(L[s:kk + 1]))
        cand = [i for i in range(leg + 2, min(kk + 2, n)) if isf[i] and H[i - 2] < lvl]
        cand = [i for i in cand if (L[i + 1:kk + 1].min() if i + 1 <= kk else np.inf) > L[i]]
        if not cand:
            continue
        if choose == "deep":
            fv = min(cand, key=lambda i: H[i - 2])
        elif choose == "last":
            fv = max(cand)
        else:
            fv = max(cand, key=lambda i: L[i] - H[i - 2])
        rows.append(dict(level=lvl, brk_i=kk, fv=fv, sc=max(kk, fv), leg_low=L[leg],
                         bot=H[fv - 2], top=L[fv], atr=atr[kk]))
    zl = [(c["st"][i], en[cf] + 1, p) for i, p, cf in lows]
    piv = (np.array([x[1] for x in zl], np.int64),          # active from this minute
           np.array([x[0] for x in zl], np.int64),          # pivot candle start minute
           np.array([x[2] * (1 - E.STOP_BUFFER) for x in zl]))  # trail stop level
    return dict(tf=tf, K=K, c=c, rows=rows, piv=piv)


def entries(D, S, mode, max_exp=48):
    """Entry minute / price / planned price for each setup (independent of stop and exit)."""
    c = S["c"]; st, en, H, C = c["st"], c["en"], c["h"], c["c"]
    n = len(st); out = []
    cid = np.repeat(np.arange(n), en - st + 1)
    for r in S["rows"]:
        sc, bot, top = r["sc"], r["bot"], r["top"]
        if sc + 1 >= n:
            continue
        w0, w1 = en[sc] + 1, en[min(sc + max_exp, n - 1)]
        touch = E.first_true(lambda x, y: D.l[x:y] <= top, w0, w1)
        if touch < 0:
            continue
        j = int(cid[touch])
        got = None
        if mode == "E0":
            got = (touch, min(top, D.o[touch]), top)
        elif mode == "E1":
            while j < n and en[j] <= w1:
                if C[j] < bot:
                    break
                if C[j] > top:
                    m = int(en[j]) + 1
                    if m < D.n:
                        got = (m, D.o[m], D.o[m])
                    break
                j += 1
        elif mode == "E2":
            trig = H[j]
            if C[j] >= bot:
                q = j + 1
                while q < n and st[q] <= w1:
                    m = E.first_true(lambda x, y: D.h[x:y] > trig, int(st[q]), int(min(en[q], w1)))
                    if m >= 0:
                        got = (m, max(trig, D.o[m]), trig)
                        break
                    if C[q] < bot:
                        break
                    q += 1
        else:
            raise ValueError(mode)
        if got:
            out.append(dict(r, entry_min=int(got[0]), entry=float(got[1]), planned=float(got[2])))
    return out


@nb.njit(cache=False)
def _sim(o, h, l, c, di, day_en, m, entry, stop, x, pact, pst, plev):
    """Two lots, stop counted first on ties, no target fill in the entry minute."""
    R = entry - stop
    t1 = entry + R
    t2 = entry + (3.0 if x == 2 else 4.0 if x == 5 else 2.0) * R
    s2 = stop
    n = len(o)
    cap = n - 1
    if x == 4:
        cap = day_en[min(di[m] + 30, len(day_en) - 1)]
        p = np.searchsorted(pact, m, side="right")
    d1 = False; d2 = False
    p1 = 0.0; p2 = 0.0; w1 = 0; w2 = 0; x1 = -1; x2 = -1   # why: 1 target, 0 stop, 2 time/end
    for j in range(m, cap + 1):
        if x == 4:
            while p < len(pact) and pact[p] <= j:
                if pst[p] >= m and plev[p] > s2:
                    s2 = plev[p]
                p += 1
        hit1 = False
        if not d1:
            if l[j] <= stop:
                p1 = stop if j == m else min(stop, o[j]); d1 = True; x1 = j
            elif j > m and h[j] >= t1:
                p1 = t1; d1 = True; w1 = 1; x1 = j; hit1 = True
        if not d2:
            if l[j] <= s2:
                p2 = s2 if j == m else min(s2, o[j]); d2 = True; x2 = j
            elif x != 4 and j > m and h[j] >= t2:
                p2 = t2; d2 = True; w2 = 1; x2 = j
        if x == 3 and hit1:
            s2 = entry                       # breakeven applies from the next minute
        if d1 and d2:
            break
    if not d1:
        p1 = c[cap]; w1 = 2; x1 = cap
    if not d2:
        p2 = c[cap]; w2 = 2; x2 = cap
    return p1, p2, w1, w2, max(x1, x2)


@nb.njit(cache=False)
def _sim_many(o, h, l, c, di, day_en, ms, ent, stp, x, pact, pst, plev):
    n = len(ms)
    gross = np.empty(n); w1 = np.empty(n, np.int64); ex = np.empty(n, np.int64)
    for i in range(n):
        p1, p2, a, b, e = _sim(o, h, l, c, di, day_en, ms[i], ent[i], stp[i], x, pact, pst, plev)
        gross[i] = (p1 - ent[i] + p2 - ent[i]) / (2 * (ent[i] - stp[i]))
        w1[i] = a; ex[i] = e
    return gross, w1, ex


def simulate(D, S, ms, ent, stp, exit_):
    return _sim_many(D.o, D.h, D.l, D.c, D.di, D.day_en, np.asarray(ms, np.int64),
                     np.asarray(ent, float), np.asarray(stp, float), XID[exit_], *S["piv"])


def trades(D, S, ents, stop_mode, exit_, reg, min_risk_mult=2.0, size="planned"):
    """Trade table: risk filter, merge same entry minute, simulate.
    size="planned": 1R = planned entry - stop (position is sized when the order is placed), so a
    limit order gapped through at the open cannot create a near-zero R (and e.g. -142R net).
    size="fill": 1R = actual fill - stop (old m1r convention, used for the parity check)."""
    t = pd.DataFrame(ents)
    base = t.bot if stop_mode == "S1" else t.leg_low
    t["stop"] = base * (1 - E.STOP_BUFFER)
    t["risk"] = t.entry - t.stop
    keep = (t.risk > 0) & (t.planned - t.stop >= min_risk_mult * E.COST_RT * t.entry)
    t = t[keep].drop_duplicates("entry_min").sort_values("entry_min").reset_index(drop=True)
    g, w1, ex = simulate(D, S, t.entry_min, t.entry, t.stop, exit_)
    t["fill_risk"] = t.risk
    if size == "planned":
        t["risk"] = t.planned - t.stop
        g = g * t.fill_risk / t.risk
    t["R_gross"] = g
    t["outcome"] = np.where(w1 == 0, "loss", "win")   # win = lot 1 did not stop out
    t["exit_min"] = ex
    t["year"] = D.t[t.entry_min.values].astype("datetime64[Y]").astype(int) + 1970
    t["R_net"] = net_r(t, E.COST_RT)
    t["regime"] = reg[t.entry_min.values]
    return t


def design_minutes(D, start=START, end=END):
    a = int(np.searchsorted(D.gday.values, np.datetime64(start)))
    b = int(np.searchsorted(D.gday.values, np.datetime64(end), side="right"))
    return np.arange(a, b)


def random_bench(D, S, t, exit_, pool, n=20, seed=1):
    """Gross R of n random entries per real trade: same stop fraction, same exit rules."""
    rng = np.random.default_rng(seed)
    frac = np.repeat((t.risk / t.entry).values, n)
    ms = pool[rng.integers(0, len(pool), len(frac))]
    ent = D.o[ms]
    g = simulate(D, S, ms, ent, ent * (1 - frac), exit_)[0]
    return float(g.mean())


def evaluate(D, S, t, exit_, pool):
    """Metrics for one scored variant. pool = minutes the random entries are drawn from."""
    s6 = score(t, 0.0006)
    if s6 is None:
        return dict(n=len(t))
    g = t.R_gross.values
    rnd = random_bench(D, S, t, exit_, design_minutes(D))
    row = dict(n=len(t), win=s6["win"], grossR=s6["grossR"], rndR=rnd, edge=s6["grossR"] - rnd,
               edge_t=(g.mean() - rnd) / (g.std(ddof=1) / np.sqrt(len(g))),
               net03=net_r(t, 0.0003).mean(), net06=s6["avgR"], net10=net_r(t, 0.0010).mean(),
               tot06=s6["totR"], maxDD06=s6["maxDD"], t06=s6["tstat"], yrs_pos06=s6["yrs_pos"])
    for y in (2021, 2022, 2023):
        row[f"y{y}"] = s6[f"y{y}"]                      # total net R @0.06
        row[f"gross{y}"] = float(t.R_gross[t.year == y].mean())
    if pool is not None:                                 # regime-matched random benchmark
        row["rndR_reg"] = random_bench(D, S, t, exit_, pool, seed=2)
    return row


def run_batch1(out="r2_batch1.pkl"):
    D = load()
    reg = regime_by_minute(D)
    dm = design_minutes(D)
    reg_pool = dm[reg[dm]]
    rows, tables = [], {}
    for tf in ("3min", "5min", "15min"):
        S = setups(D, tf)
        for em in ("E0", "E1", "E2"):
            ents = entries(D, S, em)
            for sm in ("S1", "S2"):
                for xm in ("X1", "X2", "X3", "X4"):
                    t = trades(D, S, ents, sm, xm, reg)
                    tables[(tf, em, sm, xm)] = t
                    for rg in ("all", "up"):
                        sub = t if rg == "all" else t[t.regime]
                        key = dict(tf=tf, entry=em, stop=sm, exit=xm, regime=rg)
                        rows.append(dict(key, **evaluate(D, S, sub, xm, reg_pool if rg == "up" else None)))
        print(tf, "done", flush=True)
    res = pd.DataFrame(rows)
    pd.to_pickle(res, out)
    pd.to_pickle(tables, out.replace(".pkl", "_trades.pkl"))
    return D, res, tables


if __name__ == "__main__":
    D, res, tables = run_batch1("/home/claude/bt/r2_batch1.pkl")
    # parity check against m1r for the baseline
    for tf in ("3min", "5min", "15min"):
        a = m1r.gen(D, tf, 3, max_exp=48)
        a = a[(a.result == "trade") & (a.risk_plan >= 2 * a.cost_lot)].drop_duplicates("entry_min")
        b = trades(D, setups(D, tf), entries(D, setups(D, tf), "E0"), "S1", "X1",
                   regime_by_minute(D), size="fill")
        x = a.merge(b, on="entry_min", suffixes=("_a", "_b"))
        print("parity", tf, len(a), len(b), len(x), float(abs(x.R_gross_a - x.R_gross_b).max()),
              "last date used", D.t[-1])
    print("variants scored:", len(res))
