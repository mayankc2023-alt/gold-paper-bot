"""Stock path: run 'apple' with S&P 500 history as a stand-in feed (session-only minutes, no funding)."""
import os, sys, shutil, numpy as np, pandas as pd
os.environ["PAPER_START"] = "2025-06-01"; os.environ["PAPER_MARKETS"] = "apple"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("data", "output"): shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
sys.path.insert(0, os.path.join(ROOT, "bot")); import run_paper as RP
z = np.load("/home/claude/store/spxusd_m1.npz")
F = pd.DataFrame(dict(t=pd.to_datetime(z["t"]) + pd.Timedelta(hours=5), o=z["o"], h=z["h"], l=z["l"], c=z["c"], v=0.0))
e = F.t - pd.Timedelta(hours=5); mins = e.dt.hour * 60 + e.dt.minute
F = F[(mins >= 9 * 60 + 30) & (mins < 16 * 60) & (e.dt.weekday < 5)]          # regular session only
class Fake:
    candles = staticmethod(lambda a, b, pair=None: F[(F.t >= a) & (F.t < b)].copy())
    funding_now = staticmethod(lambda pair=None: dict(ts_utc=pd.Timestamp("2025-06-01"), fr=0.0, efr=0.0, mark=np.nan, last=np.nan))
RP.main(feed=Fake, now_utc=pd.Timestamp("2025-12-31 21:00"))
