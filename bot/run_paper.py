"""Gold paper-trading bot (simulation only, never sends orders).

Each run:
 1. downloads new CoinDCX XAU-USDT 1-minute candles (cached in data/),
 2. records the current funding rate,
 3. replays strategy C1 from the paper start date with the SAME code as the backtest
    (signals on weekday hours like the backtest data; fills and exits on every minute,
    weekends included, because the perpetual trades 24/7),
 4. writes output/STATUS.md, output/trades.csv, output/equity.csv and sends optional
    Telegram alerts for new events.

Strategies tracked side by side on a virtual Rs 5,00,000 account:
  C1      every C1 signal (positions may overlap), Rs 5,000 risked per trade
  C1-one  the same signals, but only one open position at a time
  TREND   benchmark: long gold whenever the daily uptrend filter is on, sized to 10% volatility
"""
import os, sys, json, tempfile
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import engine as E, finalist as F, finalist2 as F2, m1x, tournament as TN  # noqa: E402

CFG = dict(
    start=os.environ.get("PAPER_START", "2026-12-31"),   # first gold day of paper trading
    warmup_days=300,              # history for the zigzag, the 50-day trend filter and the 200-day average (S4)
    capital_inr=500000, risk_inr=5000,
    cost_rt=0.0006,               # round-trip cost per trade, fraction of price (fees + GST + spread)
    funding_hours=4,              # CoinDCX XAU-USDT funding interval (check instrument details)
    est_offset_h=5,               # backtest data used New York standard time (UTC-5) all year
)
# market name -> (data source, symbol). Fixed for the whole test (chosen 30 Dec 2026):
# 4 commodities on CoinDCX + the 3 largest US companies by market value (Apple, Nvidia, Microsoft).
MARKETS = {"gold": ("coindcx", "B-XAU_USDT"), "silver": ("coindcx", "B-XAG_USDT"),
           "oil": ("coindcx", "B-CL_USDT"), "copper": ("coindcx", "B-COPPER_USDT"),
           "apple": ("yahoo", "AAPL"), "nvidia": ("yahoo", "NVDA"), "microsoft": ("yahoo", "MSFT")}
if os.environ.get("PAPER_MARKETS"):
    MARKETS = {k: v for k, v in MARKETS.items() if k in os.environ["PAPER_MARKETS"].split(",")}
OUT_ROOT = os.path.join(ROOT, "output")
DATA = OUT = PAIR = NAME = None


def set_market(name):
    global DATA, OUT, PAIR, NAME
    NAME, PAIR = name, MARKETS[name][1]
    DATA = os.path.join(ROOT, "data", name); OUT = os.path.join(OUT_ROOT, name)
    os.makedirs(DATA, exist_ok=True); os.makedirs(OUT, exist_ok=True)
PARAMS = json.load(open(os.path.join(HERE, "finalist.json")))["params"]


# ---------------------------------------------------------------- data
def load_cache():
    p = os.path.join(DATA, "m1.csv.gz")
    if os.path.exists(p):
        return pd.read_csv(p, parse_dates=["t"])
    return pd.DataFrame(columns=["t", "o", "h", "l", "c", "v"])


def update_data(now_utc, feed):
    df = load_cache()
    start = pd.Timestamp(CFG["start"]) - pd.Timedelta(days=CFG["warmup_days"])
    a = start if df.empty else max(start, df.t.max() + pd.Timedelta(minutes=1))
    end = now_utc.floor("min")                       # only closed minutes
    if a < end:
        new = feed.candles(a, end, pair=PAIR)
        df = pd.concat([df, new]) if len(df) else new.copy()
        df["t"] = pd.to_datetime(df["t"])
        for col in ("o", "h", "l", "c", "v"):          # an empty batch (market closed) must not turn prices into text
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna(subset=["o", "h", "l", "c"])
        df = df.drop_duplicates("t").sort_values("t").reset_index(drop=True)
        df.to_csv(os.path.join(DATA, "m1.csv.gz"), index=False)
    df["t"] = pd.to_datetime(df["t"])
    return df[df.t >= start].reset_index(drop=True)


def record_funding(feed):
    p = os.path.join(DATA, "funding.csv")
    try:
        row = feed.funding_now(pair=PAIR)
    except Exception as e:
        print("funding fetch failed:", e); row = None
    old = pd.read_csv(p, parse_dates=["ts_utc"]) if os.path.exists(p) else pd.DataFrame()
    if row:
        old = pd.concat([old, pd.DataFrame([row])], ignore_index=True)
        old.to_csv(p, index=False)
    return old


def to_engine(df):
    """DataFrame (UTC) -> engine.Data with New York standard time, like the backtest files."""
    t = (df.t - pd.Timedelta(hours=CFG["est_offset_h"])).values.astype("datetime64[m]")
    f = tempfile.NamedTemporaryFile(suffix=".npz", delete=False); f.close()
    np.savez(f.name, t=t, o=df.o.values.astype(float), h=df.h.values.astype(float),
             l=df.l.values.astype(float), c=df.c.values.astype(float))
    D = E.Data(f.name); os.unlink(f.name)
    return D


def weekday_only(df):
    """Keep the hours the backtest data had: Sun 18:00 - Fri 17:00 NY, no 17:00-18:00 break."""
    e = df.t - pd.Timedelta(hours=CFG["est_offset_h"])
    wd, hr = e.dt.weekday, e.dt.hour
    drop = (wd == 5) | ((wd == 4) & (hr >= 17)) | ((wd == 6) & (hr < 18)) | (hr == 17)
    return df[~drop].reset_index(drop=True)


# ---------------------------------------------------------------- strategy replay
def replay(full):
    sig = weekday_only(full)
    Ds = to_engine(sig)
    last_day = str(pd.Timestamp(Ds.gday[-1]).date())
    X = F.truncate(Ds, last_day)
    for d in ("day_st", "day_en", "di"):
        setattr(Ds, d, getattr(X, d))
    t = F2.run2(Ds, PARAMS, CFG["start"], last_day)
    pend = pending_orders(Ds, X)
    RAW = t.copy() if len(t) else t
    if not len(t):
        return pd.DataFrame(), pend, Ds, RAW
    # exits re-simulated on ALL minutes (weekends included)
    Df = to_engine(full)
    tf = full.t.values
    t["entry_utc"] = pd.to_datetime(t.entry_time) + pd.Timedelta(hours=CFG["est_offset_h"])
    ms = np.searchsorted(tf, t.entry_utc.values.astype("datetime64[ns]"))
    z = np.zeros(1, np.int64)
    out = []
    for i, r in t.reset_index(drop=True).iterrows():
        m = int(ms[i])
        p1, p2, w1, w2, xi = m1x._sim(Df.o, Df.h, Df.l, Df.c, np.zeros(Df.n, np.int64), z, m,
                                      float(r.entry), float(r.stop), 2, z, z, np.zeros(1))
        R_fill = r.entry - r.stop
        status = "open" if (w1 == 2 or w2 == 2) else "closed"
        gross = ((p1 - r.entry) + (p2 - r.entry)) / (2 * r.risk)
        out.append(dict(entry_utc=r.entry_utc, entry=r.entry, stop=r.stop, box_top=r.top, box_bottom=r.bot,
                        target1=r.entry + R_fill, target2=r.entry + 3 * R_fill, planned_R=r.risk,
                        exit1=p1, exit1_why={0: "stop", 1: "target", 2: "open"}[int(w1)],
                        exit2=p2, exit2_why={0: "stop", 1: "target", 2: "open"}[int(w2)],
                        exit_utc=pd.Timestamp(tf[min(int(xi), len(tf) - 1)]), status=status,
                        gross_R=gross, cost_R=CFG["cost_rt"] * r.entry / r.risk))
    T = pd.DataFrame(out)
    T["one_pos"] = F.mark_one_position(pd.DataFrame(dict(
        entry_min=np.searchsorted(tf, T.entry_utc.values.astype("datetime64[ns]")),
        exit_min=np.searchsorted(tf, T.exit_utc.values.astype("datetime64[ns]")))))
    return T, pend, Ds, RAW


def pending_orders(Ds, X):
    """Limit orders that are live right now (setup found, not filled, window not expired)."""
    c, rows = F2.setups2(Ds, PARAMS["tf"], PARAMS["K"])
    st, en, H, L = c["st"], c["en"], c["h"], c["l"]; n = len(st)
    reg = F.daily_regime(X, PARAMS["sma"], PARAMS["slope"])
    start = np.datetime64(CFG["start"]); last = Ds.n - 1
    out = []
    for r in rows:
        k = r["brk_i"]
        if Ds.gday.values[en[k]] < start:
            continue
        use = r["fb"] if (r["fb"] is not None and k + 1 < n and en[k + 1] <= last) else r["fa"]
        if use is None:
            continue
        sc = max(k, use)
        if sc + 1 >= n and use == r["fb"]:
            continue
        top, bot = L[use], H[use - 2]
        w_end = en[min(sc + PARAMS["expiry"], n - 1)]
        if sc + PARAMS["expiry"] < n - 1:          # window already over
            continue
        touched = (Ds.l[en[sc] + 1:last + 1] <= top).any() if en[sc] + 1 <= last else False
        if touched:
            continue
        stop = r["leg_low"] * (1 - E.STOP_BUFFER)
        out.append(dict(breakout_ny=str(pd.Timestamp(Ds.t[en[k]])), level=r["level"], buy_limit=top,
                        box_bottom=bot, stop=stop, planned_R=top - stop,
                        risk_ok=bool(top - stop >= PARAMS["min_risk_mult"] * E.COST_RT * top),
                        trend_up_now=bool(reg[last]),
                        candles_left=int(sc + PARAMS["expiry"] - (n - 1))))
    return pd.DataFrame(out)


# ---------------------------------------------------------------- funding, benchmark, accounts
def funding_R(T, fund):
    """Funding paid in R: each funding event while a lot is open costs fr x price on that lot."""
    if fund.empty or not len(T):
        return np.zeros(len(T))
    fund = fund.dropna(subset=["fr"]).sort_values("ts_utc")
    hrs = CFG["funding_hours"]; out = []
    for _, r in T.iterrows():
        tot = 0.0
        for lot_end, w in ((r.exit_utc, 0.5), (r.exit_utc, 0.5)):   # conservative: both lots to the last exit
            ev = pd.date_range(r.entry_utc.ceil(f"{hrs}h"), lot_end, freq=f"{hrs}h")
            for e in ev:
                j = fund.ts_utc.searchsorted(e, side="right") - 1
                fr = fund.fr.iloc[max(j, 0)]
                tot += w * fr * r.entry / r.planned_R
        out.append(tot)
    return np.array(out)


def trend_benchmark(Ds, fund):
    X = F.truncate(Ds, str(pd.Timestamp(Ds.gday[-1]).date()))
    days = pd.DatetimeIndex(X.gday[X.day_st]); close = pd.Series(X.c[X.day_en], index=days)
    reg = pd.Series(F.daily_regime(X, PARAMS["sma"], PARAMS["slope"])[X.day_st], index=days)
    ret = close.pct_change().fillna(0)
    vol = ret.rolling(60, min_periods=20).std() * np.sqrt(252)
    w = (0.10 / vol).clip(upper=3).shift(1).fillna(0) * reg.astype(float)   # decided at the prior close
    cost = w.diff().abs().fillna(0) * 0.0003
    fr = fund.fr.mean() if not fund.empty else 0.0
    fund_cost = w * fr * (24 / CFG["funding_hours"])
    r = w * ret - cost - fund_cost
    r = r[r.index >= pd.Timestamp(CFG["start"])]
    return pd.DataFrame(dict(weight=w, ret=r)).dropna()


def account(T, flag=None):
    if not len(T):
        return dict(trades=0, open=0, wins=0, net_R=0.0, inr=0, funding_inr=0)
    S = T if flag is None else T[T[flag]]
    net = S.gross_R - S.cost_R - S.funding_R
    closed = S.status == "closed"
    return dict(trades=len(S), open=int((~closed).sum()), wins=int((S.exit1_why == "target").sum()),
                net_R=round(float(net.sum()), 2), inr=round(float(net.sum()) * CFG["risk_inr"]),
                funding_inr=round(float(S.funding_R.sum()) * CFG["risk_inr"]))


# ---------------------------------------------------------------- outputs
def write_status(T, P, TB, fund, now_utc, last_px):
    a1, a2 = account(T), account(T, "one_pos")
    tb_inr = round(float(TB.ret.sum()) * CFG["capital_inr"]) if len(TB) else 0
    fr = fund.fr.iloc[-1] if not fund.empty else float("nan")
    efr = fund.efr.iloc[-1] if not fund.empty else float("nan")
    L = [f"# {NAME.title()} paper trading ({PAIR}, simulation only)",
         f"Updated {now_utc:%Y-%m-%d %H:%M} UTC ({(now_utc + pd.Timedelta(hours=5, minutes=30)):%d %b %H:%M} IST) - "
         f"last price {last_px:,.2f} - funding now {fr*100:.4f}%/{CFG['funding_hours']}h (next est. {efr*100:.4f}%)",
         f"Paper start {CFG['start']} - virtual capital Rs {CFG['capital_inr']:,} - Rs {CFG['risk_inr']:,} risked per C1 trade",
         "", "| Strategy | Trades | Open | Lot-1 wins | Net R | P&L (Rs) | Funding paid (Rs) |", "|---|---|---|---|---|---|---|",
         f"| C1 (overlapping) | {a1['trades']} | {a1['open']} | {a1['wins']} | {a1['net_R']:+.2f} | {a1['inr']:+,} | {a1['funding_inr']:,} |",
         f"| C1 one-at-a-time | {a2['trades']} | {a2['open']} | {a2['wins']} | {a2['net_R']:+.2f} | {a2['inr']:+,} | {a2['funding_inr']:,} |",
         f"| Trend-hold benchmark | - | {'long' if len(TB) and TB.weight.iloc[-1] > 0 else 'flat'} | - | - | {tb_inr:+,} | incl. |", ""]
    L += ["## Working buy orders (waiting for price to come down)"]
    if len(P):
        L += ["| Breakout (NY) | Buy limit | Stop | Planned risk | Risk filter ok | Trend up | Hours left |", "|---|---|---|---|---|---|---|"]
        L += [f"| {r.breakout_ny} | {r.buy_limit:,.2f} | {r.stop:,.2f} | {r.planned_R:,.2f} | {'yes' if r.risk_ok else 'no (skip)'} | "
              f"{'yes' if r.trend_up_now else 'no (skip)'} | {r.candles_left} |" for r in P.itertuples()]
    else:
        L += ["None right now."]
    L += ["", "## Open positions"]
    op = T[T.status == "open"] if len(T) else T
    if len(op):
        L += ["| Entry (UTC) | Entry | Stop | Target 1 | Target 2 | Lot 1 | Unrealised R |", "|---|---|---|---|---|---|---|"]
        for r in op.itertuples():
            u = ((r.exit1 - r.entry) + (last_px - r.entry if r.exit2_why == "open" else r.exit2 - r.entry)) / (2 * r.planned_R)
            L.append(f"| {r.entry_utc:%d %b %H:%M} | {r.entry:,.2f} | {r.stop:,.2f} | {r.target1:,.2f} | {r.target2:,.2f} | {r.exit1_why} | {u:+.2f} |")
    else:
        L += ["None."]
    L += ["", "## Last 10 closed trades"]
    cl = T[T.status == "closed"].tail(10) if len(T) else T
    if len(cl):
        L += ["| Entry (UTC) | Exit (UTC) | Lot 1 | Lot 2 | Net R | Rs |", "|---|---|---|---|---|---|"]
        for r in cl.itertuples():
            net = r.gross_R - r.cost_R - r.funding_R
            L.append(f"| {r.entry_utc:%d %b %H:%M} | {r.exit_utc:%d %b %H:%M} | {r.exit1_why} | {r.exit2_why} | {net:+.2f} | {net*CFG['risk_inr']:+,.0f} |")
    else:
        L += ["None yet."]
    L += ["", "_Backtest expectation for C1: about 4 trades a month, +0.24R per trade on average, long losing streaks are normal (up to 11 in a row). "
          "Judge it after 30+ trades, not after a week._"]
    open(os.path.join(OUT, "STATUS.md"), "w").write("\n".join(L) + "\n")


def notify(T, P):
    """Telegram alert for events not seen before (needs TELEGRAM_TOKEN and TELEGRAM_CHAT_ID)."""
    p = os.path.join(OUT, "events.json")
    seen = set(json.load(open(p))) if os.path.exists(p) else set()
    ev = []
    for r in (T.itertuples() if len(T) else []):
        ev.append((f"fill|{r.entry_utc}", f"PAPER BUY filled {r.entry:,.2f} | stop {r.stop:,.2f} | T1 {r.target1:,.2f} | T2 {r.target2:,.2f}"))
        if r.exit1_why != "open":
            ev.append((f"x1|{r.entry_utc}", f"Lot 1 {r.exit1_why} at {r.exit1:,.2f} (entry {r.entry:,.2f})"))
        if r.exit2_why != "open":
            net = r.gross_R - r.cost_R - r.funding_R
            ev.append((f"x2|{r.entry_utc}", f"Trade closed: lot 2 {r.exit2_why} at {r.exit2:,.2f} | net {net:+.2f}R = Rs {net*CFG['risk_inr']:+,.0f}"))
    for r in (P.itertuples() if len(P) else []):
        if r.risk_ok and r.trend_up_now:
            ev.append((f"ord|{r.breakout_ny}", f"New paper BUY LIMIT {r.buy_limit:,.2f} | stop {r.stop:,.2f} (breakout {r.breakout_ny} NY)"))
    new = [(k, m) for k, m in ev if k not in seen]
    tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if tok and chat and new:
        import urllib.request, urllib.parse
        for _, m in new[:20]:
            try:
                urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage?" +
                                       urllib.parse.urlencode(dict(chat_id=chat, text=f"[{NAME} paper] " + m)), timeout=20)
            except Exception as e:
                print("telegram failed:", e)
    json.dump(sorted(seen | {k for k, _ in ev}), open(p, "w"))
    for _, m in new:
        print("EVENT:", m)


def run_market(name, feed, now_utc):
    set_market(name)
    if feed is None:
        feed = __import__(MARKETS[name][0])
    full = update_data(now_utc, feed)
    fund = record_funding(feed)
    if len(full) < 1000:
        print(name, "not enough data yet"); return None
    T, P, Ds, RAW = replay(full)
    try:
        RACE = TN.race(Ds, RAW if len(RAW) else pd.DataFrame(columns=["entry_min", "entry", "planned", "stop"]), CFG["start"])
    except Exception as e:
        print(NAME, "race failed:", e); RACE = pd.DataFrame()
    if len(RACE):
        RACE.to_csv(os.path.join(OUT, "race_trades.csv"), index=False)
    race_sum = {}
    for sname in ("C1-trail", "FVG-4h", "RSI2-dip"):
        S = RACE[RACE.strategy == sname] if len(RACE) else RACE
        race_sum[sname] = dict(trades=int(len(S)), open=int((S.status == "open").sum()) if len(S) else 0,
                               net_R=round(float(S.R_net.sum()), 2) if len(S) else 0.0,
                               inr=round(float(S.R_net.sum()) * CFG["risk_inr"]) if len(S) else 0)
    if len(T):
        T["funding_R"] = funding_R(T, fund)
        T.to_csv(os.path.join(OUT, "trades.csv"), index=False)
    TB = trend_benchmark(Ds, fund)
    TB.to_csv(os.path.join(OUT, "trend_benchmark_daily.csv"))
    write_status(T if len(T) else pd.DataFrame(columns=["status"]), P, TB, fund, now_utc, float(full.c.iloc[-1]))
    notify(T, P)
    a1, a2 = account(T), account(T, "one_pos")
    with open(os.path.join(OUT, "STATUS.md"), "a") as f:
        f.write("\n## Strategy race on this market (same period, Rs 5,000 risk per trade)\n"
                "| Strategy | Trades | Open | Net R | P&L (Rs) |\n|---|---|---|---|---|\n" +
                f"| S1 C1 | {a1['trades']} | {a1['open']} | {a1['net_R']:+.2f} | {a1['inr']:+,} |\n" +
                "".join(f"| {k} | {v['trades']} | {v['open']} | {v['net_R']:+.2f} | {v['inr']:+,} |\n" for k, v in race_sum.items()))
    return dict(market=NAME, pair=PAIR, last=float(full.c.iloc[-1]), c1=a1, one=a2, race=race_sum,
                trend_inr=round(float(TB.ret.sum()) * CFG["capital_inr"]) if len(TB) else 0,
                orders=int(len(P)), fr=float(fund.fr.iloc[-1]) if len(fund) else float("nan"))


def main(feed=None, now_utc=None):
    now_utc = now_utc or pd.Timestamp.now(tz="UTC").tz_localize(None)
    rows = []
    for name in MARKETS:
        try:
            r = run_market(name, feed, now_utc)
            if r: rows.append(r)
        except Exception as e:            # one market failing must not stop the others
            print(f"{name} failed: {e}")
    L = ["# Paper trading dashboard (simulation only)",
         f"Updated {now_utc:%Y-%m-%d %H:%M} UTC ({(now_utc + pd.Timedelta(hours=5, minutes=30)):%d %b %H:%M} IST) - "
         f"paper start {CFG['start']} - Rs {CFG['risk_inr']:,} risked per trade, each market scored separately", "",
         "| Market | Last price | C1 trades | Open | C1 net R | C1 P&L (Rs) | One-at-a-time P&L (Rs) | Trend-hold P&L (Rs) | Working orders | Funding now |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    tot = dict(t=0, r=0.0, i=0, o=0, b=0)
    for r in rows:
        L.append(f"| [{r['market']}]({r['market']}/STATUS.md) | {r['last']:,.2f} | {r['c1']['trades']} | {r['c1']['open']} | {r['c1']['net_R']:+.2f} | "
                 f"{r['c1']['inr']:+,} | {r['one']['inr']:+,} | {r['trend_inr']:+,} | {r['orders']} | {(f"{r['fr']*100:.4f}%" if r['fr'] else "none")} |")
        tot["t"] += r["c1"]["trades"]; tot["r"] += r["c1"]["net_R"]; tot["i"] += r["c1"]["inr"]; tot["o"] += r["one"]["inr"]; tot["b"] += r["trend_inr"]
    L.append(f"| **All markets** | | {tot['t']} | | {tot['r']:+.2f} | {tot['i']:+,} | {tot['o']:+,} | {tot['b']:+,} | | |")
    L += ["", "## Strategy race (P&L in Rs, Rs 5,000 risked per trade; trades in brackets)",
          "| Market | S1 C1 | S2 C1-trail | S3 FVG-4h | S4 RSI2-dip | S5 Trend-hold |", "|---|---|---|---|---|---|"]
    tt = {k: [0, 0] for k in ("C1", "C1-trail", "FVG-4h", "RSI2-dip")}; tb = 0
    for r in rows:
        rc = r.get("race", {})
        cells = [f"{r['c1']['inr']:+,} ({r['c1']['trades']})"] + [f"{rc.get(k, {}).get('inr', 0):+,} ({rc.get(k, {}).get('trades', 0)})" for k in ("C1-trail", "FVG-4h", "RSI2-dip")]
        L.append(f"| {r['market']} | " + " | ".join(cells) + f" | {r['trend_inr']:+,} |")
        tt["C1"][0] += r["c1"]["inr"]; tt["C1"][1] += r["c1"]["trades"]; tb += r["trend_inr"]
        for k in ("C1-trail", "FVG-4h", "RSI2-dip"):
            tt[k][0] += rc.get(k, {}).get("inr", 0); tt[k][1] += rc.get(k, {}).get("trades", 0)
    L.append("| **Total** | " + " | ".join(f"**{v[0]:+,}** ({v[1]})" for v in tt.values()) + f" | **{tb:+,}** |")
    L += ["", "_Race rules are fixed (chosen 30 Dec 2026). Winner judged at the review: most net profit after costs, "
          "provided it also beats S5 Trend-hold and has 30+ trades. Funding is included for S1 only._"]
    L += ["", "_Backtest guide (2021-2025, same rules): gold profitable, silver and oil about break-even, S&P 500 index lost; "
          "copper and single US stocks untested. About 4 trades a month per market. Rules are frozen for the test: "
          "review on 1 March 2027 or after 50 trades in total, and compare C1 with trend-hold._"]
    open(os.path.join(OUT_ROOT, "STATUS.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        now = pd.Timestamp.now(tz="UTC").tz_localize(None)
        for name, (src, pair) in MARKETS.items():
            feed = __import__(src)
            d = feed.candles(now - pd.Timedelta(hours=3), now, pair=pair)
            print(name, pair, "candles fetched:", len(d), "| funding:", feed.funding_now(pair=pair))
    else:
        main()
