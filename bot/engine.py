"""Gold strategy backtest engine — Spec v0.3.1 (Model 1 + Model 2, long only).

Timestamps in the data are New York local time. The gold day runs 18:00 -> 17:00 NY,
so every timestamp is shifted +6h: a session then starts at 00:00 of its own date.
"""
import numpy as np
import pandas as pd

LEVELS = ["day", "week", "month", "year"]
NEXT_UP = {"day": "week", "week": "month", "month": "year", "year": None}
FVG_TF = {"day": "2h", "week": "8h", "month": "2D", "year": "1M"}
CONF_TF = {"day": "15min", "week": "1h", "month": "6h", "year": "1D"}
LEVEL_RANK = {"day": 0, "week": 1, "month": 2, "year": 3}

EXPIRY_CANDLES = 12      # a setup lives 12 FVG-chart candles (the "12 candles" rule)
M2_MIN_RANGE = 0.25      # Model 2: HIGH->LOW must be >= 25% of the previous period's range
STOP_BUFFER = 0.0002     # Model 1: stop 0.02% below the FVG box
COST_RT = 0.0010         # round-trip cost per lot: fees + GST + spread, 0.10% of price


class Data:
    def __init__(self, path="/home/claude/store/m1.npz"):
        d = np.load(path)
        self.t = d["t"]
        self.o, self.h, self.l, self.c = d["o"], d["h"], d["l"], d["c"]
        self.n = len(self.t)
        ts = pd.DatetimeIndex(self.t.astype("datetime64[ns]")) + pd.Timedelta(hours=6)
        self.ts = ts
        self.gday = ts.floor("D")
        dow = self.gday.dayofweek.values
        wk = self.gday - pd.to_timedelta(dow, unit="D")
        self.keys = {
            "2h": ts.floor("2h").asi8, "8h": ts.floor("8h").asi8,
            "2D": (wk + pd.to_timedelta((dow // 2) * 2, unit="D")).asi8,
            "1M": self.gday.to_period("M").asi8,
            "15min": ts.floor("15min").asi8, "1h": ts.floor("1h").asi8,
            "6h": ts.floor("6h").asi8, "1D": self.gday.asi8,
            "day": self.gday.asi8, "week": wk.asi8, "month": self.gday.to_period("M").asi8,
        }
        self._candles = {}

    def candles(self, key):
        if key in self._candles:
            return self._candles[key]
        k = self.keys[key]
        st = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
        en = np.r_[st[1:] - 1, self.n - 1]
        C = dict(start=st, end=en, o=self.o[st], c=self.c[en],
                 h=np.maximum.reduceat(self.h, st), l=np.minimum.reduceat(self.l, st))
        C["cid"] = np.repeat(np.arange(len(st)), en - st + 1)  # minute -> candle index
        self._candles[key] = C
        return C


def period_refs(D, level, variant):
    """Reference HIGH/LOW for each period of a level (from the previous period, or the
    previous 12 months for the year level)."""
    pkey = "month" if level == "year" else level
    P = D.candles(pkey)
    hi_src = D.h if variant == "wick" else D.c
    lo_src = D.l if variant == "wick" else D.c
    n = len(P["start"])
    refH = np.full(n, np.nan); refL = np.full(n, np.nan)
    iH = np.full(n, -1); iL = np.full(n, -1)
    look = 12 if level == "year" else 1
    for p in range(look, n):
        s, e = P["start"][p - look], P["end"][p - 1]
        a = int(np.argmax(hi_src[s:e + 1])); b = int(np.argmin(lo_src[s:e + 1]))
        refH[p], iH[p] = hi_src[s + a], s + a
        refL[p], iL[p] = lo_src[s + b], s + b
    return dict(P=P, H=refH, L=refL, iH=iH, iL=iL)


def bias_events(D, level, variant, refs):
    """Break events of a level: +1 when an FVG-chart candle closes above the reference
    HIGH, -1 when it closes below the reference LOW."""
    C = D.candles(FVG_TF[level])
    P = refs["P"]
    pcid = D.candles("month" if level == "year" else level)["cid"]
    per = pcid[C["start"]]
    H, L = refs["H"][per], refs["L"][per]
    up = C["c"] > H; dn = C["c"] < L
    idx = np.r_[C["end"][up], C["end"][dn]]
    dr = np.r_[np.ones(up.sum()), -np.ones(dn.sum())]
    o = np.argsort(idx, kind="stable")
    return idx[o], dr[o]


def bias_at(ev, i):
    idx, dr = ev
    j = np.searchsorted(idx, i, side="left") - 1
    return 0 if j < 0 else int(dr[j]), (int(idx[j]) if j >= 0 else -1)


def first_true(mask_fn, s, e, chunk=40000):
    """First index in [s, e] where mask_fn(slice) is True, else -1."""
    while s <= e:
        z = min(e, s + chunk - 1)
        m = np.flatnonzero(mask_fn(s, z + 1))
        if len(m):
            return s + int(m[0])
        s = z + 1
    return -1


def simulate_exits(D, m_entry, entry, stop, t1, t2, targets_from):
    n1 = D.n - 1
    si = first_true(lambda a, b: D.l[a:b] <= stop, m_entry, n1)
    lim = si if si >= 0 else n1
    a1 = first_true(lambda a, b: D.h[a:b] >= t1, targets_from, lim)
    a2 = first_true(lambda a, b: D.h[a:b] >= t2, targets_from, lim)
    out = {}
    for lot, ti, tp in (("lot1", a1, t1), ("lot2", a2, t2)):
        if ti >= 0 and (si < 0 or ti < si):
            out[lot] = (ti, tp, "target")
        elif si >= 0:
            px = stop if si == m_entry else min(stop, D.o[si])
            out[lot] = (si, px, "stop")
        else:
            out[lot] = (n1, D.c[n1], "open")
    return out


def conf_entry(D, level, m0, w_end, lo_ok, hi_ok, cancel_below):
    """'Higher close' entry: from the confirmation candle that holds the first touch,
    the first candle closing higher than the previous one, within [lo_ok, hi_ok].
    Cancelled if a confirmation candle closes below cancel_below first."""
    K = D.candles(CONF_TF[level])
    j = K["cid"][m0]
    while j < len(K["start"]) and K["end"][j] <= w_end:
        cc = K["c"][j]
        if cc < cancel_below:
            return None
        if j > 0 and cc > K["c"][j - 1] and lo_ok <= cc <= hi_ok:
            return int(K["end"][j]), float(cc)
        j += 1
    return None


def run_model1(D, level, variant, entry_mode, N, refs, up_ev):
    C = D.candles(FVG_TF[level]); nC = len(C["start"])
    P = refs["P"]; trades = []; stats = dict(periods=0, breaks=0, filtered=0, nofvg=0, noentry=0)
    for p in range(len(P["start"])):
        H = refs["H"][p]
        if np.isnan(H):
            continue
        stats["periods"] += 1
        a, b = C["cid"][P["start"][p]], C["cid"][P["end"][p]]
        ks = np.flatnonzero(C["c"][a:b + 1] > H)
        if not len(ks):
            continue
        k = a + int(ks[0]); stats["breaks"] += 1
        bias = (1, -1) if up_ev is None else bias_at(up_ev, C["end"][k] + 1)
        if bias[0] != 1:
            stats["filtered"] += 1; continue
        if k + 1 >= nC:
            continue
        ls = max(0, k - N) + int(np.argmin(C["l"][max(0, k - N):k + 1]))
        fv = None
        for i in range(k + 1, ls + 1, -1):
            if C["h"][i - 2] < C["l"][i]:
                fv = i; break
        if fv is None:
            stats["nofvg"] += 1; continue
        bot, top = C["h"][fv - 2], C["l"][fv]
        sc = max(fv, k); s = C["end"][sc] + 1; w_end = C["end"][min(sc + EXPIRY_CANDLES, nC - 1)]
        if s > w_end:
            continue
        touch = first_true(lambda x, y: D.l[x:y] <= top, s, w_end)
        if touch < 0:
            stats["noentry"] += 1; continue
        stop = bot * (1 - STOP_BUFFER)
        if entry_mode == "touch":
            m_entry, entry = touch, min(top, D.o[touch]); tf = touch + 1
        else:
            r = conf_entry(D, level, touch, w_end, bot, top, bot)
            if r is None:
                stats["noentry"] += 1; continue
            m_entry, entry = r[0] + 1, r[1]; tf = m_entry
            if m_entry >= D.n:
                continue
        R = entry - stop
        if R <= 0:
            stats["noentry"] += 1; continue
        t1, t2 = entry + R, entry + 2 * R
        ex = simulate_exits(D, m_entry, entry, stop, t1, t2, tf)
        trades.append(dict(model="M1", level=level, variant=variant, entry_mode=entry_mode, N=N,
            period=str(D.gday[P["start"][p]].date()), H=H, iH=int(refs["iH"][p]),
            k_break=int(k), break_close=float(C["c"][k]), leg_start=int(ls),
            fvg_c1=int(fv - 2), fvg_c3=int(fv), box_bot=float(bot), box_top=float(top),
            bias_idx=bias[1], m_touch=int(touch), m_entry=int(m_entry), entry=float(entry),
            entry_type="FVG", stop=float(stop), t1=float(t1), t2=float(t2), R=float(R), ex=ex))
    return trades, stats


def run_model2(D, level, variant, entry_mode, refs, up_ev):
    C = D.candles(FVG_TF[level]); nC = len(C["start"])
    P = refs["P"]; trades = []
    stats = dict(periods=0, triggers=0, filtered=0, handoff=0, noentry=0, cancelled=0)
    lo_src = D.l if variant == "wick" else D.c
    for p in range(len(P["start"])):
        H = refs["H"][p]
        if np.isnan(H):
            continue
        stats["periods"] += 1
        prev_range = refs["H"][p] - refs["L"][p]
        iH = refs["iH"][p]; pend = P["end"][p]
        a, b = C["cid"][P["start"][p]], C["cid"][pend]
        seg = lo_src[iH + 1:C["end"][b] + 1]
        if not len(seg):
            continue
        cm = np.minimum.accumulate(seg)
        trig = None
        for k in range(a, b + 1):
            if C["c"][k] > H:
                break
            Lk = cm[C["end"][k] - (iH + 1)]
            if H - Lk >= M2_MIN_RANGE * prev_range and C["c"][k] > Lk + 0.5 * (H - Lk):
                trig = (k, Lk); break
        if trig is None:
            continue
        k, L = trig; stats["triggers"] += 1
        iL = iH + 1 + int(np.argmin(seg[:C["end"][k] - iH]))
        mid = L + 0.5 * (H - L)
        bias = (1, -1) if up_ev is None else bias_at(up_ev, C["end"][k] + 1)
        if bias[0] != 1:
            stats["filtered"] += 1; continue
        cL = C["cid"][iL]
        last = min(k + EXPIRY_CANDLES, nC - 1)
        fvgs = [(i, C["h"][i - 2], C["l"][i]) for i in range(cL + 2, last + 1) if C["h"][i - 2] < C["l"][i]]
        dead = set()
        Hf2 = float(D.h[iL:C["end"][k] + 1].max()); iHf2 = iL + int(np.argmax(D.h[iL:C["end"][k] + 1]))
        s, w_end = C["end"][k] + 1, C["end"][last]
        armed = None; result = None; prev_cc = None
        K = D.candles(CONF_TF[level])
        m = s
        dirty = True; box = None; max_bb = -np.inf; frozen = False
        while m <= w_end:
            cid = C["cid"][m]
            if m == C["start"][cid]:
                dirty = True
                if cid > k + 1 and C["c"][cid - 1] > H:
                    stats["handoff"] += 1; result = "handoff"; break
            ote = Hf2 - 0.705 * (Hf2 - L); stp = Hf2 - 0.786 * (Hf2 - L)
            if dirty:
                box = None; max_bb = -np.inf
                for (i, bb, tt) in fvgs:
                    if C["end"][i] < m and i not in dead:
                        max_bb = max(max_bb, bb)
                        if tt > ote and bb < mid and (box is None or tt > box[2]):
                            box = (i, bb, tt)
                dirty = False
            if entry_mode == "touch":
                if box is not None and D.l[m] <= box[2]:
                    result = ("FVG", m, min(box[2], D.o[m]), stp, box, Hf2, iHf2, ote); break
                if D.l[m] <= ote:
                    result = ("OTE", m, min(ote, D.o[m]), stp, None, Hf2, iHf2, ote); break
            else:
                if armed is None:
                    if box is not None and D.l[m] <= box[2]:
                        armed = ("FVG", box, stp, Hf2, iHf2, ote); frozen = True
                    elif D.l[m] <= ote:
                        armed = ("OTE", None, stp, Hf2, iHf2, ote); frozen = True
                kc = K["cid"][m]
                if m == K["end"][kc]:
                    cc = K["c"][kc]
                    stp_now = armed[2] if armed else stp
                    if cc < stp_now:
                        stats["cancelled"] += 1; result = "cancel"; break
                    if armed and armed[0] == "FVG" and cc < armed[1][1]:
                        dead.add(armed[1][0]); armed = None; dirty = True   # fell through the FVG -> OTE (M2-5)
                    elif armed and prev_cc is not None and cc > prev_cc:
                        ok = (armed[1][1] <= cc <= armed[1][2]) if armed[0] == "FVG" else (cc <= mid)
                        if ok:
                            result = (armed[0], m, float(cc), armed[2], armed[1], armed[3], armed[4], armed[5]); break
                    prev_cc = K["c"][kc]
            if D.c[m] < max_bb:
                for (i, bb, tt) in fvgs:
                    if C["end"][i] < m and D.c[m] < bb and i not in dead:
                        dead.add(i)
                dirty = True
            if not frozen and D.h[m] > Hf2:
                Hf2 = float(D.h[m]); iHf2 = m; dirty = True
            m += 1
        if not isinstance(result, tuple):
            if result is None:
                stats["noentry"] += 1
            continue
        etype, me, entry, stop, box, Hf2e, iHf2e, ote = result
        if entry_mode == "touch":
            m_entry, tf = me, me + 1
        else:
            m_entry = me + 1; tf = m_entry
            if m_entry >= D.n:
                continue
        R = entry - stop
        if R <= 0:
            stats["noentry"] += 1; continue
        t1, t2 = entry + R, H
        ex = simulate_exits(D, m_entry, entry, stop, t1, t2, tf)
        trades.append(dict(model="M2", level=level, variant=variant, entry_mode=entry_mode, N=0,
            period=str(D.gday[P["start"][p]].date()), H=float(H), iH=int(iH), L=float(L), iL=int(iL),
            mid=float(mid), k_trig=int(k), trig_close=float(C["c"][k]), fib2_top=float(Hf2e),
            i_fib2_top=int(iHf2e), ote705=float(ote),
            fvg_c1=(int(box[0]) - 2 if box else -1), fvg_c3=(int(box[0]) if box else -1),
            box_bot=(float(box[1]) if box else np.nan), box_top=(float(box[2]) if box else np.nan),
            bias_idx=bias[1], m_entry=int(m_entry), entry=float(entry), entry_type=etype,
            stop=float(stop), t1=float(t1), t2=float(t2), R=float(R), ex=ex))
    return trades, stats


def finish(D, tr):
    e1, e2 = tr["ex"]["lot1"], tr["ex"]["lot2"]
    p1, p2 = e1[1] - tr["entry"], e2[1] - tr["entry"]
    cost = COST_RT * tr["entry"]
    tr["exit1_i"], tr["exit1_px"], tr["exit1_why"] = e1
    tr["exit2_i"], tr["exit2_px"], tr["exit2_why"] = e2
    tr["pnl_usd_gross"] = p1 + p2
    tr["pnl_usd_net"] = p1 + p2 - 2 * cost
    tr["R_gross"] = (p1 + p2) / (2 * tr["R"])
    tr["R_net"] = (p1 + p2 - 2 * cost) / (2 * tr["R"])
    tr["outcome"] = ("open" if "open" in (e1[2], e2[2]) else
                     "full win" if e1[2] == e2[2] == "target" else
                     "lot 1 win, lot 2 stop" if e1[2] == "target" else "loss")
    del tr["ex"]
    return tr
