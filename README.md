# BTC Edge Test — independent prospective paper tournament

Paper only. No broker credentials, real orders or automatic live promotion. GitHub Actions observes public Bitstamp BTC/USD quotes every hour at minute 17 UTC. Read [REPORT.md](REPORT.md) for the leaderboard and state.json for observed quotes, targets, simulated fills and accounting after the first successful run.

Ten independent USD 10,000 simulated accounts: CA-LS25-R10, normal cost, no-band control, ETX-1 quote challenger, WCO-7 price challenger, ARM50, Cycle50, Short25-calendar, BTC buy-and-hold and Cash.

All except normal-cost pay 80bp per transaction side plus modeled bid/ask spread; normal pays 40bp. Short positions use spot-price proxies and adverse 3bp/day estimated funding. Futures execution, basis, margin, market depth and liquidation are not modeled. ETX uses observed executable quotes only, not candle highs/lows. WCO-7 and ETX are experimental. Exact original UDS-LS25, OFREV, OFAC-7, BACM and CAO50 protocols are not reproduced or changed here.

Completed UTC candles only; missing or revised candles stop execution. No historical paper fills. Duplicate timestamps are ignored. The state pins the Python code SHA and model lineup; changes require a new experiment. GitHub Actions scheduling is best-effort and may be delayed or missed. No real-money trading is implemented.

## Run
Python 3.12, standard library only.

    python -m unittest discover -s tests -v
    python paper.py

Open Actions for job status. The workflow commits state and report together. Disable the workflow to stop it. Never store API keys in this repository. This repo is currently public; all data is public market data and simulated balances.
