# BTC Edge Test — independent prospective paper tournament

Paper only. No broker credentials, real orders or automatic live promotion. GitHub Actions requests public Bitstamp BTC/USD quotes on an hourly schedule at minute 17 UTC. Read [REPORT.md](REPORT.md) for the leaderboard and state.json for observed quotes, targets, simulated fills and accounting after the first successful run.

The fleet recovery workflow also checks the three tournament ledgers when the hourly transition observer finishes. If the oldest quote is over 55 minutes old, it requests a fresh tournament run unless one is active or started in the last 15 minutes. The observer always fetches new quotes. Publishing retries reuse the same observation. The [performance dashboard](performance.html) flags a latest mark older than three hours, even if another workflow recently republished the site.

## Positions and closed trades

The [performance dashboard](performance.html#reviews) covers 24 independent USD 10,000 paper accounts across the core, frozen and recovered groups. Expand an exit review or select an account to see when it opened, how long it has been held and what can close it. The open positions CSV uses the same observation as the dashboard.

The [closed trade history](performance.html#closed-trades) starts with all accounts. It records a trade when a fill reduces a position to zero or reverses it. A reversal starts a new trade at the same quote. Partial reductions, funding and changes in market value can affect P&L while a position stays open.

- OFAC-7 uses the seven-day deadline saved with the observed signal. A new active signal can extend the holding before an exit occurs.
- Calendar shorts end at the first valid quote of the next UTC year. ETX may need a later quote to complete its limit exit when switching to cash. WCO-7 can adjust size during the short period.
- Buy-and-hold benchmarks have no scheduled exit. Other signals may have a recurring decision window without a known exit date.

Each successful observation refreshes [the audit](ANALYTICS.md), [analytics.json](analytics.json), [fills.csv](fills.csv) and [closed_trades.csv](closed_trades.csv). Run `python analytics.py` to rebuild them from existing ledgers without fetching quotes or creating fills.

## Core accounts

The ten core accounts are CA-LS25-R10, normal cost, no-band control, ETX-1 quote challenger, WCO-7 price challenger, ARM50, Cycle50, Short25-calendar, BTC buy-and-hold and Cash.

All except normal-cost pay 80bp per transaction side plus modeled bid/ask spread; normal pays 40bp. Short positions use spot-price proxies and adverse 3bp/day estimated funding. Futures execution, basis, margin, market depth and liquidation are not modeled. ETX uses observed executable quotes only, not candle highs/lows. WCO-7 and ETX are experimental. Exact original UDS-LS25, OFREV, OFAC-7, BACM and CAO50 protocols are not reproduced or changed here.

Completed UTC candles only; missing or revised candles stop execution. No historical paper fills. Duplicate timestamps are ignored. The state pins the Python code SHA and model lineup; changes require a new experiment. GitHub Actions scheduling is best-effort and may be delayed or missed. No real-money trading is implemented.

## Run
Python 3.12, standard library only.

    python -m unittest discover -s tests -v
    python paper.py

Open Actions for job status. The workflow commits state and report together. Disable the workflow to stop it. Never store API keys in this repository. This repo is currently public; all data is public market data and simulated balances.
