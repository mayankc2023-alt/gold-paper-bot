"""Free US stock prices from Yahoo Finance's public chart endpoint (no key). Read-only.

Yahoo keeps 1-minute bars for about 30 days and 1-hour bars for about 2 years. Older history
(only needed to warm up the trend filter and the outer highs) is filled with 1-hour bars, each
stored as one row at the start of its hour; that gives the same 1-hour candles to the strategy.
Paper fills and exits always use real 1-minute bars, because paper trading starts recently."""
import time, json, urllib.request, urllib.parse
import pandas as pd

HEADERS = {"User-Agent": "Mozilla/5.0 (gold-paper-bot)"}


def _chart(symbol, interval, a, b, tries=4):
    q = urllib.parse.urlencode(dict(interval=interval, period1=int(a.timestamp()), period2=int(b.timestamp()),
                                    includePrePost="false"))
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?{q}"
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=30) as r:
                js = json.loads(r.read().decode())
            res = (js.get("chart", {}).get("result") or [None])[0]
            if not res or "timestamp" not in res:
                return pd.DataFrame(columns=["t", "o", "h", "l", "c", "v"])
            qd = res["indicators"]["quote"][0]
            df = pd.DataFrame(dict(t=pd.to_datetime(res["timestamp"], unit="s"), o=qd["open"], h=qd["high"],
                                   l=qd["low"], c=qd["close"], v=qd.get("volume")))
            return df.dropna(subset=["o", "h", "l", "c"])
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(3 * (k + 1))


def candles(start_utc, end_utc, pair):
    a, b = pd.Timestamp(start_utc), pd.Timestamp(end_utc)
    now = pd.Timestamp.now(tz="UTC").tz_localize(None)
    cut = max(a, now - pd.Timedelta(days=28))          # 1-minute bars only exist for ~30 days
    parts = []
    if a < cut:                                         # older part: hourly bars
        x = a
        while x < cut:
            y = min(x + pd.Timedelta(days=180), cut)
            parts.append(_chart(pair, "60m", x, y)); x = y; time.sleep(0.5)
    x = cut
    while x < b:                                        # recent part: minute bars, 7 days per call
        y = min(x + pd.Timedelta(days=7), b)
        parts.append(_chart(pair, "1m", x, y)); x = y; time.sleep(0.5)
    if not parts:
        return pd.DataFrame(columns=["t", "o", "h", "l", "c", "v"])
    df = pd.concat(parts).drop_duplicates("t").sort_values("t")
    return df[(df.t >= a) & (df.t < b)].reset_index(drop=True)


def funding_now(pair):
    """Stocks have no funding; recorded as zero so all markets share one format."""
    return dict(ts_utc=pd.Timestamp.now(tz="UTC").tz_localize(None).floor("s"), fr=0.0, efr=0.0,
                mark=float("nan"), last=float("nan"))
