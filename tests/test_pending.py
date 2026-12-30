import os, sys, shutil, numpy as np, pandas as pd
os.environ["PAPER_START"] = "2026-06-01"; os.environ["PAPER_MARKETS"] = "gold"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("data", "output"): shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
sys.path.insert(0, os.path.join(ROOT, "bot")); import run_paper as RP
z = np.load("/home/claude/store/m1.npz")
FULL = pd.DataFrame(dict(t=pd.to_datetime(z["t"]) + pd.Timedelta(hours=5), o=z["o"], h=z["h"], l=z["l"], c=z["c"], v=0.0))
class Fake:
    candles = staticmethod(lambda a, b, pair=None: FULL[(FULL.t >= a) & (FULL.t < b)].copy())
    funding_now = staticmethod(lambda pair=None: dict(ts_utc=pd.Timestamp("2026-06-01"), fr=0.0000441, efr=0.000126, mark=np.nan, last=np.nan))
RP.main(feed=Fake, now_utc=pd.Timestamp("2026-09-08 08:30"))
# weekend filter check on synthetic minutes (UTC): Sat 12:00 UTC must be dropped, Mon 12:00 UTC kept,
# Sun 22:30 UTC (=17:30 EST, daily break) dropped, Sun 23:30 UTC (=18:30 EST) kept
w = pd.DataFrame(dict(t=pd.to_datetime(["2026-09-05 12:00", "2026-09-07 12:00", "2026-09-06 22:30", "2026-09-06 23:30", "2026-09-04 22:30"])))
print("kept:", RP.weekday_only(w).t.dt.strftime("%a %H:%M").tolist())
