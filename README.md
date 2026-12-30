# Gold paper-trading bot (simulation only)

This bot **never places real orders and needs no API keys.** Every hour it reads free public prices for **7 markets**:
- CoinDCX futures: **gold (B-XAU_USDT), silver (B-XAG_USDT), crude oil (B-CL_USDT) and copper (B-COPPER_USDT)**.
- Yahoo Finance: **Apple (AAPL), Nvidia (NVDA) and Microsoft (MSFT)**, the three largest US companies by market value when the test started (30 Dec 2026).

Stocks are paper-only here: CoinDCX doesn't offer them, and stocks have no funding cost. It simulates strategy C1 on each one exactly as backtested, scoring each market separately, next to a simple trend-hold benchmark. Running 7 markets gives about 25–30 trades a month, so a first verdict comes in 1–2 months.

Backtest guide (2021–2025, same rules): gold was profitable, silver and oil were about break-even, and the S&P 500 index lost. Copper and individual stocks haven't been tested.

**The rules are frozen for the whole test.** Changing them daily after a few trades just chases luck. Review date: **1 March 2027, or after 50 trades in total**, whichever comes first.

## Strategy race (5 strategies on every market)
| # | Strategy | Idea |
|---|---|---|
| S1 | C1 | The finalist: the friend's Model 1, refined |
| S2 | C1-trail | Same entries as C1; lot 2 follows the trend with a trailing stop instead of a fixed 3R target |
| S3 | FVG-4h | Buys pullbacks into 4-hour Fair Value Gaps while the daily trend is up |
| S4 | RSI2-dip | Buys short, sharp dips in long uptrends; sells after a bounce or 10 days |
| S5 | Trend-hold | Benchmark: hold while the daily trend is up |

All five are fixed and run on the same markets at the same time. The winner is decided at the review: the most net profit after costs, provided it also beats S5 and has 30+ trades. S4 needs about 200 days of history, so on newer CoinDCX contracts it may stay idle at first.

## What it tracks
| Strategy | What it does |
|---|---|
| C1 (overlapping) | Every C1 signal, ₹5,000 risked per trade; positions may overlap |
| C1 one-at-a-time | The same signals, but it skips new trades while one is open |
| Trend-hold benchmark | Long gold whenever the daily uptrend filter is on, sized to 10% volatility |

Costs: 0.06% of price per round trip, plus the real CoinDCX funding rate, which the bot records every run.

## Set it up on GitHub (free, runs while your PC is off): about 15 minutes
1. Sign in at github.com with your **personal** account (not a work one). Click **+ → New repository**. Name it `gold-paper-bot`, choose **Private**, and click **Create repository**.
2. On the new repo page, click **uploading an existing file**. Drag in **everything inside** the unzipped `gold-paper-bot` folder: `bot`, `data`, `output`, `tests`, `.github`, `requirements.txt`, `README.md`, `run_local.bat` and `.gitignore`. Click **Commit changes**.
   - If the `.github` folder didn't upload, open **Actions → set up a workflow yourself**, name the file `paper.yml`, paste in the contents of `.github/workflows/paper.yml`, and commit.
3. Go to **Settings → Actions → General → Workflow permissions**, choose **Read and write permissions**, and click **Save**.
4. Open the **Actions** tab, enable workflows if asked, then click **gold-paper → Run workflow**.
   - **What you should see:** a green tick after about 3–5 minutes. The first run downloads about 300 days of price history for each of the 7 markets (allow up to 15 minutes). Later runs take about 1 minute.
   - Then open `output/STATUS.md` in the repo: it shows the account table, working buy orders, open positions and closed trades.
5. After that it runs **every hour by itself**. GitHub sometimes starts runs a few minutes late. Nothing is missed when that happens, because each run replays every minute since the paper start.

### Optional: Telegram alerts on your phone
1. In Telegram, message **@BotFather** → `/newbot` → follow the steps, then copy the **token** it gives you.
2. Send any message to your new bot. Then open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and copy the number after `"chat":{"id":`.
3. In the repo, go to **Settings → Secrets and variables → Actions → New repository secret**. Add `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`. Never paste the token into code or chat.

You'll then get messages for new buy orders, fills, lot-1 exits and closed trades.

## Files the bot writes
- `output/STATUS.md`: the dashboard for all markets. Read this.
- `output/<market>/STATUS.md`: each market's working orders, open positions and trades.
- `output/<market>/trades.csv`: every paper trade, with entry, stop, targets, exits, gross R, costs and funding.
- `output/<market>/trend_benchmark_daily.csv`: the benchmark's daily returns.
- `data/<market>/m1.csv.gz`: cached prices. `data/<market>/funding.csv`: funding rates recorded each run.

## How to judge it
- **Expect about 4 trades a month per market, so roughly 25–30 in total.** US stocks only trade 9:30–16:00 New York time (20:00–02:30 IST), Monday–Friday. Nothing happens while gold's daily trend is down, and that's by design.
- **Losing streaks of up to 11 trades happened in the backtest.** Judge it after **30+ trades** (roughly 6–8 months), not after a week.
- **Compare C1 with the trend-hold row.** If C1 doesn't beat it after costs and funding, the setup isn't adding value.

## Settings
`PAPER_START` (environment variable, default `2026-12-31`) sets the first trading day counted. `PAPER_MARKETS` (for example `gold,apple`) limits which markets run. The default is all seven. The strategy parameters are in `bot/finalist.json`; don't change them during the test.

## Running on your own Windows PC instead (optional)
Install Python 3.13, then in this folder run `py -3.13 -m pip install -r requirements.txt` once. After that, double-click `run_local.bat` (or schedule it hourly in Windows Task Scheduler). It also works if GitHub can't reach CoinDCX or Yahoo: some sites block requests from cloud servers. Yahoo's feed is free but unofficial, so if it stops working, the stock rows will show an error while the other markets carry on.

## Checks done before hand-over
- `tests/test_fakefeed.py` replays June–November 2026 gold through the bot. Its trades matched the backtest exactly: 4 of 4, with identical entries and results.
- `tests/test_pending.py` confirms the working-order display and the weekend filter.
- `tests/test_stock.py` runs the stock path, using S&P 500 history as a stand-in.
- `tests/test_multi.py` runs gold and silver together. Silver matched its backtest on 61 of 63 trades. The two differences come from the bot's shorter warm-up history and only affect the first weeks.
- Both tests need the HistData files, which aren't included.
