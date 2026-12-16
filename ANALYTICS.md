# Paper performance and reconciliation

Quote timestamp: 2026-12-16T03:47:07+00:00

Accounts: 24; fills: 14; closed trades: 0; reconciled: True

| Strategy | Net P&L | Realized net | Unrealized net | Closed | Win rate | PF | Reconciled |
|---|---:|---:|---:|---:|---:|---:|---|
| CA-LS25-R10 | 116.31 | -5.41 | 121.72 | 0 | — | — | True |
| CA-LS25-R10-normal | 126.31 | -5.41 | 131.72 | 0 | — | — | True |
| CA-LS25-no-band | 116.31 | -5.41 | 121.72 | 0 | — | — | True |
| ETX-1-quote-challenger | 250.60 | -4.65 | 255.25 | 0 | — | — | True |
| WCO-7-price-challenger | 116.31 | -5.41 | 121.72 | 0 | — | — | True |
| ARM50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Cycle50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Short25-calendar | 116.31 | -5.41 | 121.72 | 0 | — | — | True |
| BTC-buy-hold | -638.82 | 3.14 | -641.95 | 0 | — | — | True |
| Cash | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle-macro | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-halving | -577.54 | 0.00 | -577.54 | 0 | — | — | True |
| BACM-buy-hold | -577.54 | 0.00 | -577.54 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-40bp | 127.76 | -5.39 | 133.15 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-80bp | 117.65 | -5.39 | 123.04 | 0 | — | — | True |
| OFAC-7-Recovered-v1-40bp | -721.28 | 0.00 | -721.28 | 0 | — | — | True |
| OFAC-7-Recovered-v1-80bp | -758.10 | 0.00 | -758.10 | 0 | — | — | True |

## Methodology

Average-cost fills; flat-to-flat episodes; all funding treated as realized cash expense; observed mark excursions only; zero risk-free rate; BTC raw midpoint benchmark; no actual fills or market impact.

Net realized includes all posted funding and fees allocated to closed quantity; net unrealized includes remaining opening fees. Their sum reconciles to total P&L. Closed trades are flat-to-flat position episodes, not individual fills. MFE/MAE use observed marks and fills, not intrahour highs/lows. Execution versus midpoint is modeled quote cost, not measured live slippage.

Risk metrics: minimum 30 completed daily pairs and elapsed days; HAC7 at 90 contiguous pairs, HAC30 and 30-day paired bootstrap CI at 180, conservative quarter-Kelly diagnostic at 365. Deflated Sharpe withheld without complete trial registry. No claim of statistically validated alpha.

Machine-readable analytics.json; fill audit fills.csv; closed-trade ledger closed_trades.csv.
