# Paper performance and reconciliation

Quote timestamp: 2026-12-18T07:20:35+00:00

Accounts: 24; fills: 14; closed trades: 0; reconciled: True

| Strategy | Net P&L | Realized net | Unrealized net | Closed | Win rate | PF | Reconciled |
|---|---:|---:|---:|---:|---:|---:|---|
| CA-LS25-R10 | 110.48 | -6.93 | 117.41 | 0 | — | — | True |
| CA-LS25-R10-normal | 120.48 | -6.93 | 127.41 | 0 | — | — | True |
| CA-LS25-no-band | 110.48 | -6.93 | 117.41 | 0 | — | — | True |
| ETX-1-quote-challenger | 244.77 | -6.17 | 250.94 | 0 | — | — | True |
| WCO-7-price-challenger | 110.48 | -6.93 | 117.41 | 0 | — | — | True |
| ARM50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Cycle50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Short25-calendar | 110.48 | -6.93 | 117.41 | 0 | — | — | True |
| BTC-buy-hold | -621.71 | 3.14 | -624.85 | 0 | — | — | True |
| Cash | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle-macro | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-halving | -560.98 | 0.00 | -560.98 | 0 | — | — | True |
| BACM-buy-hold | -560.98 | 0.00 | -560.98 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-40bp | 123.18 | -6.91 | 130.09 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-80bp | 113.07 | -6.90 | 119.98 | 0 | — | — | True |
| OFAC-7-Recovered-v1-40bp | -709.18 | 0.00 | -709.18 | 0 | — | — | True |
| OFAC-7-Recovered-v1-80bp | -746.05 | 0.00 | -746.05 | 0 | — | — | True |

## Methodology

Average-cost fills; flat-to-flat episodes; all funding treated as realized cash expense; observed mark excursions only; zero risk-free rate; BTC raw midpoint benchmark; no actual fills or market impact.

Net realized includes all posted funding and fees allocated to closed quantity; net unrealized includes remaining opening fees. Their sum reconciles to total P&L. Closed trades are flat-to-flat position episodes, not individual fills. MFE/MAE use observed marks and fills, not intrahour highs/lows. Execution versus midpoint is modeled quote cost, not measured live slippage.

Risk metrics: minimum 30 completed daily pairs and elapsed days; HAC7 at 90 contiguous pairs, HAC30 and 30-day paired bootstrap CI at 180, conservative quarter-Kelly diagnostic at 365. Deflated Sharpe withheld without complete trial registry. No claim of statistically validated alpha.

Machine-readable analytics.json; fill audit fills.csv; closed-trade ledger closed_trades.csv.
