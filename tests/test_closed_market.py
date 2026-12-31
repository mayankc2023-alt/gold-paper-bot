"""A second run where the feed returns an empty batch (market closed) must still work."""
import os, sys, shutil, numpy as np, pandas as pd
os.environ["PAPER_START"] = "2025-06-01"; os.environ["PAPER_MARKETS"] = "apple"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("data", "output"): shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
sys.path.insert(0, os.path.join(ROOT, "bot")); import run_paper as RP
z = np.load("/home/claude/store/spxusd_m1.npz")
F = pd.DataFrame(dict(t=pd.to_datetime(z["t"]) + pd.Timedelta(hours=5), o=z["o"], h=z["h"], l=z["l"], c=z["c"], v=0.0))
F = F[F.t < "2025-12-19 21:00"]
class Fake:
    @staticmethod
    def candles(a, b, pair=None):
        d = F[(F.t >= a) & (F.t < b)].copy()
        return d if len(d) else pd.DataFrame(columns=["t", "o", "h", "l", "c", "v"])
    funding_now = staticmethod(lambda pair=None: dict(ts_utc=pd.Timestamp("2025-06-01"), fr=0.0, efr=0.0, mark=np.nan, last=np.nan))
RP.main(feed=Fake, now_utc=pd.Timestamp("2025-12-20 01:00"))      # first run
RP.main(feed=Fake, now_utc=pd.Timestamp("2025-12-20 05:00"))      # market closed: empty batch
print("second run OK")
