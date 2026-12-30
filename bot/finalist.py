"""Parameterised strategy runner + the frozen finalist.

run_finalist(D, start, end) -> trade table (one row per trade, entry gold day in [start, end]).
Parameters come from finalist.json. Data after `end` is cut off before anything is computed;
earlier data is all used as warm-up (levels, ATR, daily SMA), so results do not depend on `start`.
Column one_pos marks the trades that would be taken with only one position open at a time.
"""
import copy
import json
import os
import numpy as np
import pandas as pd
import m1x

HERE = os.path.dirname(os.path.abspath(__file__))


def truncate(D, end):
    """Copy of D holding only minutes whose gold day is <= end."""
    n = int(np.searchsorted(D.gday.values, np.datetime64(end), side="right"))
    X = copy.copy(D)
    for a in ("t", "o", "h", "l", "c"):
        setattr(X, a, getattr(D, a)[:n])
    X.ts, X.gday, X.n = D.ts[:n], D.gday[:n], n
    X.keys = {k: v[:n] for k, v in D.keys.items()}
    X._candles = {}
    day = X.gday.asi8
    X.day_st = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    X.day_en = np.r_[X.day_st[1:] - 1, n - 1]
    X.di = np.repeat(np.arange(len(X.day_st)), X.day_en - X.day_st + 1)
    return X


def daily_regime(D, sma=50, look=10):
    close = pd.Series(D.c[D.day_en]); s = close.rolling(sma).mean()
    up = ((close > s) & (s > s.shift(look))).values
    prev = D.di - 1
    return np.where(prev >= 0, up[np.maximum(prev, 0)], False)


def passes(D, S, e, filt):
    """Quality filters. F1-F4 are known at the breakout; F5 at the entry."""
    c = S["c"]; k = e["brk_i"]
    disp = (c["c"][k] - e["level"]) / c["atr"][k]
    box = (e["top"] - e["bot"]) / c["atr"][k]
    ses = 2 <= pd.Timestamp(D.t[e["entry_min"]]).hour < 12
    return {None: True, "F1": disp >= .5, "F2": disp >= .75, "F3": box >= .25, "F4": box >= .5,
            "F5": ses, "F6": disp >= .5 and ses, "F7": disp >= .5 and box >= .25 and ses}[filt]


def mark_one_position(t):
    flag = np.zeros(len(t), bool); busy = -1
    for i, (a, b) in enumerate(zip(t.entry_min.values, t.exit_min.values)):
        if a > busy:
            flag[i] = True; busy = b
    return flag


def run(D, p, start, end):
    """Trade table for parameter dict p."""
    X = truncate(D, end)
    S = m1x.setups(X, p["tf"], p["K"], start=str(X.gday[0].date()), end=end, choose=p["choose"])
    ents = m1x.entries(X, S, p["entry"], p["expiry"])
    a = np.datetime64(start)
    ents = [e for e in ents if X.gday.values[e["entry_min"]] >= a and passes(X, S, e, p["filter"])]
    if not ents:
        return pd.DataFrame()
    reg = daily_regime(X, p["sma"], p["slope"])
    t = m1x.trades(X, S, ents, p["stop"], p["exit"], reg, min_risk_mult=p["min_risk_mult"])
    if p["regime"] == "up":
        t = t[t.regime].reset_index(drop=True)
    t["one_pos"] = mark_one_position(t)
    t["entry_time"] = X.t[t.entry_min.values]
    t["exit_time"] = X.t[t.exit_min.values]
    return t


def run_finalist(D, start, end):
    with open(os.path.join(HERE, "finalist.json")) as f:
        return run(D, json.load(f)["params"], start, end)
