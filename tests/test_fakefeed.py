"""Validation: feed old HistData gold through the bot as if it were live, compare with the backtest."""
import os, sys, shutil, numpy as np, pandas as pd
os.environ["PAPER_START"] = "2026-06-01"; os.environ["PAPER_MARKETS"] = "gold"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("data", "output"):
    shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
sys.path.insert(0, os.path.join(ROOT, "bot"))
import run_paper as RP
z = np.load("/home/claude/store/m1.npz")
FULL = pd.DataFrame(dict(t=pd.to_datetime(z["t"]) + pd.Timedelta(hours=5), o=z["o"], h=z["h"], l=z["l"], c=z["c"], v=0.0))
class Fake:
    @staticmethod
    def candles(a, b, pair=None):
        return FULL[(FULL.t >= a) & (FULL.t < b)].copy()
    @staticmethod
    def funding_now(pair=None):
        return dict(ts_utc=pd.Timestamp("2026-06-01"), fr=0.0000441, efr=0.000126, mark=np.nan, last=np.nan)
RP.main(feed=Fake, now_utc=pd.Timestamp("2026-11-13 22:00"))
bot = pd.read_csv(os.path.join(ROOT, "output", "gold", "trades.csv"), parse_dates=["entry_utc"])
bt = pd.read_csv("/home/claude/bt/final_C1_check2.csv", parse_dates=["entry_time"])
bt = bt[bt.entry_time >= "2026-06-01"]; bt["entry_utc"] = bt.entry_time + pd.Timedelta(hours=5)
m = bot.merge(bt, on="entry_utc", how="outer", indicator=True, suffixes=("_bot", "_bt"))
print("bot", len(bot), "backtest", len(bt), m._merge.value_counts().to_dict())
b = m[m._merge == "both"]
print("max |gross diff|", float((b.gross_R - b.R_gross).abs().max()), "| entry diff", float((b.entry_bot - b.entry_bt).abs().max()))
