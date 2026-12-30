"""Two markets at once (gold + silver); silver trades must match the silver backtest."""
import os, sys, shutil, numpy as np, pandas as pd
os.environ["PAPER_START"] = "2025-06-01"; os.environ["PAPER_MARKETS"] = "gold,silver"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("data", "output"): shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
sys.path.insert(0, os.path.join(ROOT, "bot")); import run_paper as RP
def load(p):
    z = np.load(p); return pd.DataFrame(dict(t=pd.to_datetime(z["t"]) + pd.Timedelta(hours=5), o=z["o"], h=z["h"], l=z["l"], c=z["c"], v=0.0))
SRC = {"B-XAU_USDT": load("/home/claude/store/m1.npz"), "B-XAG_USDT": load("/home/claude/store/xagusd_m1.npz")}
class Fake:
    candles = staticmethod(lambda a, b, pair=None: SRC[pair][(SRC[pair].t >= a) & (SRC[pair].t < b)].copy())
    funding_now = staticmethod(lambda pair=None: dict(ts_utc=pd.Timestamp("2025-06-01"), fr=0.0000441, efr=0.000126, mark=np.nan, last=np.nan))
RP.main(feed=Fake, now_utc=pd.Timestamp("2025-12-31 21:00"))
bot = pd.read_csv(os.path.join(ROOT, "output", "silver", "trades.csv"), parse_dates=["entry_utc"])
bt = pd.read_csv("/home/claude/mk/c1_xagusd_trades.csv", parse_dates=["entry_time"])
bt = bt[bt.entry_time >= "2025-06-01"]; bt["entry_utc"] = bt.entry_time + pd.Timedelta(hours=5)
m = bot.merge(bt, on="entry_utc", how="outer", indicator=True, suffixes=("_bot", "_bt"))
b = m[m._merge == "both"]
print("silver: bot", len(bot), "backtest", len(bt), m._merge.value_counts().to_dict(),
      "max |gross diff|", round(float((b.gross_R - b.R_gross).abs().max()), 6))
