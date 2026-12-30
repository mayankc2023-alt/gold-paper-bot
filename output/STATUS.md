# Paper trading dashboard (simulation only)
Updated 2026-12-30 14:55 UTC (30 Dec 20:25 IST) - paper start 2026-12-31 - Rs 5,000 risked per trade, each market scored separately

| Market | Last price | C1 trades | Open | C1 net R | C1 P&L (Rs) | One-at-a-time P&L (Rs) | Trend-hold P&L (Rs) | Working orders | Funding now |
|---|---|---|---|---|---|---|---|---|---|
| [gold](gold/STATUS.md) | 3,559.29 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | 0.0119% |
| [silver](silver/STATUS.md) | 41.40 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | 0.0132% |
| [oil](oil/STATUS.md) | 76.93 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | none |
| [copper](copper/STATUS.md) | 5.53 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | none |
| [apple](apple/STATUS.md) | 342.84 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | none |
| [nvidia](nvidia/STATUS.md) | 138.49 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | none |
| [microsoft](microsoft/STATUS.md) | 465.00 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | none |
| **All markets** | | 0 | | +0.00 | +0 | +0 | +0 | | |

## Strategy race (P&L in Rs, Rs 5,000 risked per trade; trades in brackets)
| Market | S1 C1 | S2 C1-trail | S3 FVG-4h | S4 RSI2-dip | S5 Trend-hold |
|---|---|---|---|---|---|
| gold | +0 (0) | +0 (0) | +0 (0) | +0 (0) | +0 |
| silver | +0 (0) | +0 (0) | +0 (0) | +0 (0) | +0 |
| oil | +0 (0) | +0 (0) | +0 (0) | +0 (0) | +0 |
| copper | +0 (0) | +0 (0) | +0 (0) | +0 (0) | +0 |
| apple | +0 (0) | +0 (0) | +0 (0) | +0 (0) | +0 |
| nvidia | +0 (0) | +0 (0) | +0 (0) | +0 (0) | +0 |
| microsoft | +0 (0) | +0 (0) | +0 (0) | +0 (0) | +0 |
| **Total** | **+0** (0) | **+0** (0) | **+0** (0) | **+0** (0) | **+0** |

_Race rules are fixed (chosen 30 Dec 2026). Winner judged at the review: most net profit after costs, provided it also beats S5 Trend-hold and has 30+ trades. Funding is included for S1 only._

_Backtest guide (2021-2025, same rules): gold profitable, silver and oil about break-even, S&P 500 index lost; copper and single US stocks untested. About 4 trades a month per market. Rules are frozen for the test: review on 1 March 2027 or after 50 trades in total, and compare C1 with trend-hold._
