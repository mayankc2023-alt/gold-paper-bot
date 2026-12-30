"""Paper start = the last day of data: no trades yet, the bot must still write a dashboard."""
import os, sys, shutil, numpy as np, pandas as pd
os.environ["PAPER_START"] = "2026-11-13"; os.environ["PAPER_MARKETS"] = "gold"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("data", "output"): shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
sys.path.insert(0, os.path.join(ROOT, "bot")); import run_paper as RP
z = np.load("/home/claude/store/m1.npz")
F = pd.DataFrame(dict(t=pd.to_datetime(z["t"]) + pd.Timedelta(hours=5), o=z["o"], h=z["h"], l=z["l"], c=z["c"], v=0.0))
class Fake:
    candles = staticmethod(lambda a, b, pair=None: F[(F.t >= a) & (F.t < b)].copy())
    funding_now = staticmethod(lambda pair=None: dict(ts_utc=pd.Timestamp("2026-11-13"), fr=0.0000441, efr=0.000126, mark=np.nan, last=np.nan))
RP.main(feed=Fake, now_utc=pd.Timestamp("2026-11-13 12:00"))
