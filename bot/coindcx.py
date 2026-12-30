"""CoinDCX public market data (no API key needed). Used only to READ prices; never places orders."""
import time
import json
import urllib.request
import urllib.parse
import pandas as pd

BASE = "https://public.coindcx.com"
PAIR = "B-XAU_USDT"          # gold perpetual future, USDT-margined
HEADERS = {"User-Agent": "gold-paper-bot/1.0"}


def _get(url, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # network hiccup: wait and retry
            if k == tries - 1:
                raise
            time.sleep(2 * (k + 1))


def candles(start_utc, end_utc, resolution="1", pair=PAIR, chunk_hours=16):
    """1-minute (resolution '1') candles between two UTC timestamps, as a DataFrame
    [t (UTC, naive), o, h, l, c, v]. Fetched in chunks; duplicates removed."""
    start, end = pd.Timestamp(start_utc), pd.Timestamp(end_utc)
    step = pd.Timedelta(hours=chunk_hours)
    rows, a = [], start
    while a < end:
        b = min(a + step, end)
        q = urllib.parse.urlencode(dict(pair=pair, resolution=resolution, pcode="f",
                                        **{"from": int(a.timestamp()), "to": int(b.timestamp())}))
        js = _get(f"{BASE}/market_data/candlesticks?{q}")
        if js.get("s") == "ok":
            rows += js.get("data", [])
        a = b
        time.sleep(0.15)    # stay far below the public rate limit
    if not rows:
        return pd.DataFrame(columns=["t", "o", "h", "l", "c", "v"])
    df = pd.DataFrame(rows)
    df["t"] = pd.to_datetime(df["time"], unit="ms")
    df = df.rename(columns={"open": "o", "high": "h", "low": "l", "close": "c", "volume": "v"})
    df = df[["t", "o", "h", "l", "c", "v"]].astype({"o": float, "h": float, "l": float, "c": float, "v": float})
    df = df.drop_duplicates("t").sort_values("t").reset_index(drop=True)
    return df[(df.t >= start) & (df.t < end)]


def funding_now(pair=PAIR):
    """Current funding rate (fr), estimated next (efr), mark price (mp) and last price (ls)."""
    js = _get(f"{BASE}/market_data/v3/current_prices/futures/rt")
    p = js.get("prices", {}).get(pair, {})
    return dict(ts_utc=pd.Timestamp.now(tz="UTC").tz_localize(None).floor("s"),
                fr=float(p.get("fr", "nan")), efr=float(p.get("efr", "nan")),
                mark=float(p.get("mp", "nan")), last=float(p.get("ls", "nan")))
