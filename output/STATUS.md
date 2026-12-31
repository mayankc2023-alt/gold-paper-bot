# Paper trading dashboard (simulation only)
Updated 2026-12-31 22:37 UTC (01 Jan 04:07 IST) - paper start 2026-12-31 - Rs 5,000 risked per trade, each market scored separately

| Market | Last price | C1 trades | Open | C1 net R | C1 P&L (Rs) | One-at-a-time P&L (Rs) | Trend-hold P&L (Rs) | Working orders | Funding now |
|---|---|---|---|---|---|---|---|---|---|
| [gold](gold/STATUS.md) | 3,586.49 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | 0.0046% |
| [silver](silver/STATUS.md) | 42.47 | 0 | 0 | +0.00 | +0 | +0 | +0 | 3 | 0.0032% |
| [oil](oil/STATUS.md) | 80.77 | 0 | 0 | +0.00 | +0 | +0 | +0 | 2 | none |
| [copper](copper/STATUS.md) | 6.03 | 0 | 0 | +0.00 | +0 | +0 | +0 | 2 | none |
| [apple](apple/STATUS.md) | 337.33 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | none |
| [nvidia](nvidia/STATUS.md) | 134.85 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | none |
| [microsoft](microsoft/STATUS.md) | 457.31 | 0 | 0 | +0.00 | +0 | +0 | +0 | 0 | none |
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
