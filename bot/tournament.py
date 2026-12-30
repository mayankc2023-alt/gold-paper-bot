"""Strategy race: several fixed strategies run side by side on the same markets (paper only).

  S1 C1          the current finalist (friend's Model 1, refined): run in run_paper.py
  S2 C1-trail    same entries as C1; lot 1 at 1R, lot 2 rides the trend with a stop
                 3 x daily ATR below the highest price since entry; max 3 open
  S3 FVG-4h      buy the top of the most recent untapped 4-hour Fair Value Gap (size >= 0.5 x ATR)
                 while the daily trend is up; stop 0.5 x ATR below the gap; lot 1 at 2R,
                 lot 2 trails like S2; max 3 open
  S4 RSI2-dip    when the daily close is above its 200-day average and the 2-day RSI is below 10,
                 buy at the next open; sell at the next open after a close above the 5-day average,
                 or after 10 days; emergency stop 3 x ATR; max 2 open
  S5 TREND       benchmark in run_paper.py: hold while the daily trend filter is on

All rules were fixed on 30 Dec 2026 from the backtest rounds and are NOT tuned during the race.
Costs: 0.06% of price per round trip. Signals and exits use weekday hours (like the backtests).
"""
import numpy as np, pandas as pd, numba as nb
import m1r

COST = 0.0006


class Mk:
    """Daily bars and per-minute 'last completed day' values from an engine.Data."""
    def __init__(self, D):
        self.D = D
        g = D.gday + pd.to_timedelta(np.where(D.gday.dayofweek == 6, 1, 0), unit="D")   # Sunday stub -> Monday
        key = g.asi8
        st = np.flatnonzero(np.r_[True, key[1:] != key[:-1]]); en = np.r_[st[1:] - 1, D.n - 1]
        self.days = pd.DatetimeIndex(g[st]); self.day_en = en
        self.di = np.repeat(np.arange(len(st)), en - st + 1)
        d = pd.DataFrame(dict(o=D.o[st], h=np.maximum.reduceat(D.h, st), l=np.minimum.reduceat(D.l, st), c=D.c[en]),
                         index=self.days)
        pc = d.c.shift(1).fillna(d.c)
        tr = np.maximum(d.h - d.l, np.maximum((d.h - pc).abs(), (d.l - pc).abs()))
        d["atr14"] = tr.rolling(14).mean()
        for n in (5, 50, 200):
            d[f"sma{n}"] = d.c.rolling(n).mean()
        d["th"] = (d.c > d.sma50) & (d.sma50 > d.sma50.shift(20))
        diff = d.c.diff()
        up = diff.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
        dn = (-diff.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
        d["rsi2"] = 100 * up / (up + dn)
        self.d = d
        prev = self.di - 1
        self.m_atr = np.where(prev >= 0, d.atr14.values[np.maximum(prev, 0)], np.nan)
        self.m_th = np.where(prev >= 0, d.th.values[np.maximum(prev, 0)], False).astype(bool)


@nb.njit(cache=False)
def sim2(o, h, l, c, atr, m, entry, stop, t1, t2):
    """Lot 1 target t1; lot 2 target t2 or (t2<=0) chandelier 3 x daily ATR. Stop first on ties.
    Returns p1, x1, p2, x2, done1, done2."""
    n = len(o)
    d1 = False; d2 = False; p1 = 0.0; p2 = 0.0; x1 = n - 1; x2 = n - 1
    hh = entry; s2 = stop
    for j in range(m, n):
        if t2 <= 0 and j > m and not np.isnan(atr[j]):
            lv = hh - 3.0 * atr[j]
            if lv > s2:
                s2 = lv
        if not d1:
            if l[j] <= stop:
                p1 = stop if j == m else min(stop, o[j]); d1 = True; x1 = j
            elif j > m and h[j] >= t1:
                p1 = t1; d1 = True; x1 = j
        if not d2:
            if l[j] <= s2:
                p2 = s2 if j == m else min(s2, o[j]); d2 = True; x2 = j
            elif t2 > 0 and j > m and h[j] >= t2:
                p2 = t2; d2 = True; x2 = j
        if d1 and d2:
            break
        if j > m and h[j] > hh:
            hh = h[j]
    if not d1:
        p1 = c[n - 1]
    if not d2:
        p2 = c[n - 1]
    return p1, x1, p2, x2, d1, d2


def _two_lot(M, m, entry, planned, stop, t1r, t2r, name):
    D = M.D; fr = entry - stop; R = planned - stop
    p1, x1, p2, x2, d1, d2 = sim2(D.o, D.h, D.l, D.c, M.m_atr, m, entry, stop, entry + t1r * fr,
                                  entry + t2r * fr if t2r else 0.0)
    return dict(strategy=name, entry_time=pd.Timestamp(D.t[m]), entry=entry, stop=stop, R=R,
                exit_time=pd.Timestamp(D.t[max(x1, x2)]), status="closed" if (d1 and d2) else "open",
                R_net=((p1 - entry) + (p2 - entry) - 2 * COST * entry) / (2 * R), _x=max(x1, x2), _m=m)


def run_c1trail(M, c1, cap=3):
    out, open_ex = [], []
    for r in c1.sort_values("entry_min").itertuples():
        m = int(r.entry_min)
        open_ex = [x for x in open_ex if x >= m]
        if len(open_ex) >= cap:
            continue
        t = _two_lot(M, m, r.entry, r.planned, r.stop, 1, 0, "C1-trail")
        open_ex.append(t["_x"] if t["status"] == "closed" else 10**12); out.append(t)
    return out


def run_fvg4h(M, g=0.5, cap=3, life=12):
    D = M.D; k = m1r.candles(D, "4h")
    st, en, H, L, atr = k["st"], k["en"], k["h"], k["l"], k["atr"]
    n = len(st); live = []; out = []; open_ex = []
    for j in range(n):
        live = [f for f in live if j <= f[0] + life]
        a, z = int(st[j]), int(en[j]) + 1
        while live and a < z:
            hit = np.flatnonzero(D.l[a:z] <= max(f[1] for f in live))
            if not len(hit):
                break
            m = a + int(hit[0]); top, stop = live[-1][1], live[-1][2]
            if D.l[m] <= top and M.m_th[m]:
                open_ex = [x for x in open_ex if x >= m]
                entry = min(top, D.o[m])
                if len(open_ex) < cap and entry > stop:
                    t = _two_lot(M, m, entry, top, stop, 2, 0, "FVG-4h")
                    open_ex.append(t["_x"] if t["status"] == "closed" else 10**12); out.append(t)
            live = [f for f in live if f[1] < D.l[m]]
            a = m + 1
        if j >= 14 and H[j - 2] < L[j] and L[j] - H[j - 2] >= g * atr[j]:
            live.append((j, L[j], H[j - 2] - 0.5 * atr[j]))
    return out


def run_rsi2(M, X=10, sma=200, cap=2):
    d = M.d; o, l, c = d.o.values, d.l.values, d.c.values
    s = d[f"sma{sma}"].values; s5 = d.sma5.values; rsi = d.rsi2.values; atr = d.atr14.values
    out, pos, buy, n = [], [], False, len(d)
    def close(p, i, px, status="closed"):
        out.append(dict(strategy="RSI2-dip", entry_time=d.index[p[0]], entry=p[1], stop=p[1] - p[2], R=p[2],
                        exit_time=d.index[i], status=status, R_net=(px - p[1] - COST * p[1]) / p[2]))
    for i in range(n):
        keep = []
        for p in pos:
            (close(p, i, o[i]) if (p[3] or i - p[0] >= 10) else keep.append(p))
        pos = keep
        if buy and len(pos) < cap:
            pos.append([i, o[i], 3 * atr[i - 1], False])
        keep = []
        for p in pos:
            stp = p[1] - p[2]
            if l[i] <= stp:
                close(p, i, min(stp, o[i]))
            else:
                p[3] = bool(c[i] > s5[i]); keep.append(p)
        pos = keep
        buy = bool(c[i] > s[i] and rsi[i] < X and not np.isnan(atr[i]))
    for p in pos:
        close(p, n - 1, c[-1], "open")
    return out


def race(D, c1_trades, start):
    """All tournament strategies on one market; returns a DataFrame of trades entered on/after start."""
    M = Mk(D)
    rows = run_c1trail(M, c1_trades) + run_fvg4h(M) + run_rsi2(M)
    T = pd.DataFrame(rows)
    if not len(T):
        return T
    T = T[T.entry_time >= pd.Timestamp(start)].drop(columns=[c for c in ("_x", "_m") if c in T], errors="ignore")
    return T.reset_index(drop=True)
