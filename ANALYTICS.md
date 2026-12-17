# Paper performance and reconciliation

Quote timestamp: 2026-12-17T05:57:04+00:00

Accounts: 24; fills: 14; closed trades: 0; reconciled: True

| Strategy | Net P&L | Realized net | Unrealized net | Closed | Win rate | PF | Reconciled |
|---|---:|---:|---:|---:|---:|---:|---|
| CA-LS25-R10 | 99.91 | -6.17 | 106.08 | 0 | — | — | True |
| CA-LS25-R10-normal | 109.91 | -6.17 | 116.08 | 0 | — | — | True |
| CA-LS25-no-band | 99.91 | -6.17 | 106.08 | 0 | — | — | True |
| ETX-1-quote-challenger | 234.21 | -5.40 | 239.61 | 0 | — | — | True |
| WCO-7-price-challenger | 99.91 | -6.17 | 106.08 | 0 | — | — | True |
| ARM50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Cycle50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Short25-calendar | 99.91 | -6.17 | 106.08 | 0 | — | — | True |
| BTC-buy-hold | -576.74 | 3.14 | -579.88 | 0 | — | — | True |
| Cash | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle-macro | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-halving | -515.06 | 0.00 | -515.06 | 0 | — | — | True |
| BACM-buy-hold | -515.06 | 0.00 | -515.06 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-40bp | 111.45 | -6.15 | 117.60 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-80bp | 101.36 | -6.14 | 107.50 | 0 | — | — | True |
| OFAC-7-Recovered-v1-40bp | -659.98 | 0.00 | -659.98 | 0 | — | — | True |
| OFAC-7-Recovered-v1-80bp | -697.05 | 0.00 | -697.05 | 0 | — | — | True |

## Methodology

Average-cost fills; flat-to-flat episodes; all funding treated as realized cash expense; observed mark excursions only; zero risk-free rate; BTC raw midpoint benchmark; no actual fills or market impact.

Net realized includes all posted funding and fees allocated to closed quantity; net unrealized includes remaining opening fees. Their sum reconciles to total P&L. Closed trades are flat-to-flat position episodes, not individual fills. MFE/MAE use observed marks and fills, not intrahour highs/lows. Execution versus midpoint is modeled quote cost, not measured live slippage.

Risk metrics: minimum 30 completed daily pairs and elapsed days; HAC7 at 90 contiguous pairs, HAC30 and 30-day paired bootstrap CI at 180, conservative quarter-Kelly diagnostic at 365. Deflated Sharpe withheld without complete trial registry. No claim of statistically validated alpha.

Machine-readable analytics.json; fill audit fills.csv; closed-trade ledger closed_trades.csv.
