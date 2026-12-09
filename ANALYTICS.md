# Paper performance and reconciliation

Quote timestamp: 2026-12-09T22:12:14+00:00

Accounts: 24; fills: 10; closed trades: 0; reconciled: True

| Strategy | Net P&L | Realized net | Unrealized net | Closed | Win rate | PF | Reconciled |
|---|---:|---:|---:|---:|---:|---:|---|
| CA-LS25-R10 | -167.91 | -0.77 | -167.14 | 0 | — | — | True |
| CA-LS25-R10-normal | -157.91 | -0.77 | -157.14 | 0 | — | — | True |
| CA-LS25-no-band | -167.91 | -0.77 | -167.14 | 0 | — | — | True |
| ETX-1-quote-challenger | -33.62 | -0.01 | -33.61 | 0 | — | — | True |
| WCO-7-price-challenger | -167.91 | -0.77 | -167.14 | 0 | — | — | True |
| ARM50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Cycle50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Short25-calendar | -167.91 | -0.77 | -167.14 | 0 | — | — | True |
| BTC-buy-hold | 507.83 | 3.14 | 504.69 | 0 | — | — | True |
| Cash | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle-macro | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-halving | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-buy-hold | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-40bp | -154.90 | -0.76 | -154.14 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-80bp | -164.73 | -0.76 | -163.97 | 0 | — | — | True |
| OFAC-7-Recovered-v1-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFAC-7-Recovered-v1-80bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |

## Methodology

Average-cost fills; flat-to-flat episodes; all funding treated as realized cash expense; observed mark excursions only; zero risk-free rate; BTC raw midpoint benchmark; no actual fills or market impact.

Net realized includes all posted funding and fees allocated to closed quantity; net unrealized includes remaining opening fees. Their sum reconciles to total P&L. Closed trades are flat-to-flat position episodes, not individual fills. MFE/MAE use observed marks and fills, not intrahour highs/lows. Execution versus midpoint is modeled quote cost, not measured live slippage.

Risk metrics: minimum 30 completed daily pairs and elapsed days; HAC7 at 90 contiguous pairs, HAC30 and 30-day paired bootstrap CI at 180, conservative quarter-Kelly diagnostic at 365. Deflated Sharpe withheld without complete trial registry. No claim of statistically validated alpha.

Machine-readable analytics.json; fill audit fills.csv; closed-trade ledger closed_trades.csv.
