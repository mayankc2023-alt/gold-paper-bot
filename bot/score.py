"""Re-score trade tables at any round-trip cost (fraction of price per lot)."""
import numpy as np, pandas as pd


def net_r(t, cost):
    gross_usd = t.R_gross * 2 * t.risk
    return (gross_usd - 2 * cost * t.entry) / (2 * t.risk)


def score(t, cost, years=(2021, 2022, 2023)):
    if len(t) < 2:
        return None
    r = net_r(t, cost).values
    eq = np.cumsum(r)
    dd = float(np.max(np.maximum.accumulate(np.r_[0, eq])[1:] - eq))
    yr = pd.Series(r, index=t.year.values).groupby(level=0).sum()
    sd = r.std(ddof=1)
    out = dict(n=len(r), win=float((t.outcome != "loss").mean()), avgR=float(r.mean()),
               totR=float(r.sum()), grossR=float(t.R_gross.mean()), maxDD=dd,
               tstat=float(r.mean() / sd * np.sqrt(len(r))) if sd > 0 else np.nan,
               yrs_pos=int(sum(yr.get(y, 0) > 0 for y in years)), med_risk=float(t.risk.median()))
    for y in years:
        out[f"y{y}"] = float(yr.get(y, 0))
    return out
