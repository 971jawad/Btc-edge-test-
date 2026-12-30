# Paper performance and reconciliation

Quote timestamp: 2026-12-30T22:32:58+00:00

Accounts: 24; fills: 18; closed trades: 2; reconciled: True

| Strategy | Net P&L | Realized net | Unrealized net | Closed | Win rate | PF | Reconciled |
|---|---:|---:|---:|---:|---:|---:|---|
| CA-LS25-R10 | -150.32 | -16.46 | -133.85 | 0 | — | — | True |
| CA-LS25-R10-normal | -140.32 | -16.46 | -123.85 | 0 | — | — | True |
| CA-LS25-no-band | -150.32 | -16.46 | -133.85 | 0 | — | — | True |
| ETX-1-quote-challenger | -16.03 | -15.70 | -0.33 | 0 | — | — | True |
| WCO-7-price-challenger | -150.32 | -16.46 | -133.85 | 0 | — | — | True |
| ARM50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Cycle50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Short25-calendar | -150.32 | -16.46 | -133.85 | 0 | — | — | True |
| BTC-buy-hold | 375.69 | 3.14 | 372.55 | 0 | — | — | True |
| Cash | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle-macro | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-halving | 444.23 | 0.00 | 444.23 | 0 | — | — | True |
| BACM-buy-hold | 444.23 | 0.00 | 444.23 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-40bp | -138.53 | -16.42 | -122.11 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-80bp | -148.37 | -16.41 | -131.97 | 0 | — | — | True |
| OFAC-7-Recovered-v1-40bp | -170.84 | -326.90 | 156.06 | 1 | 0.0% | 0.00 | True |
| OFAC-7-Recovered-v1-80bp | -287.86 | -403.98 | 116.13 | 1 | 0.0% | 0.00 | True |

## Open positions and exit reviews

13 open positions and 11 cash accounts. Review times are UTC. The trade history changes only when the strategy records a fill.

| Strategy | Side | Opened (UTC) | Review (UTC) | Exit rule |
|---|---|---|---|---|
| CA-LS25-R10 | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T00:00:00+00:00 | The first valid quote in the new UTC year closes the short. The new signal determines whether the account holds cash or goes long. |
| CA-LS25-R10-normal | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T00:00:00+00:00 | The first valid quote in the new UTC year closes the short. The new signal determines whether the account holds cash or goes long. |
| CA-LS25-no-band | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T00:00:00+00:00 | The first valid quote in the new UTC year closes the short. The new signal determines whether the account holds cash or goes long. |
| ETX-1-quote-challenger | short | 2026-12-09T22:03:05+00:00 | 2027-01-01T00:00:00+00:00 | At the first valid quote after the calendar change, a long target reverses the short immediately. A cash target places a limit exit with a 24-hour deadline. It can fill earlier, or at the first quote at or after the deadline. |
| Short25-calendar | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T00:00:00+00:00 | The first valid quote in the new UTC year closes the calendar short and moves this account to cash. |
| UDS-LS25-Recovered-v1-40bp | short | 2026-12-08T22:17:24+00:00 | 2027-01-01T00:00:00+00:00 | The first valid quote in the new UTC year closes the short. The new signal determines whether the account holds cash or goes long. |
| UDS-LS25-Recovered-v1-80bp | short | 2026-12-08T22:17:24+00:00 | 2027-01-01T00:00:00+00:00 | The first valid quote in the new UTC year closes the short. The new signal determines whether the account holds cash or goes long. |
| WCO-7-price-challenger | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T00:00:00+00:00 | The first valid quote in the new UTC year closes the short. The new signal determines whether the account holds cash or goes long. The seven-day rule adjusts size and does not set an exit date. |
| OFAC-7-Recovered-v1-40bp | long | 2026-12-29T09:43:57+00:00 | 2027-01-05T09:43:57+00:00 | The hold lasts seven days from the observed signal. The first valid quote at or after expiry closes the long unless a fresh signal renews the hold. |
| OFAC-7-Recovered-v1-80bp | long | 2026-12-29T09:43:57+00:00 | 2027-01-05T09:43:57+00:00 | The hold lasts seven days from the observed signal. The first valid quote at or after expiry closes the long unless a fresh signal renews the hold. |
| BACM-buy-hold | long | 2026-12-14T01:56:50+00:00 | No fixed date | This benchmark has no scheduled exit. A partial sale leaves the position open. |
| BACM-halving | long | 2026-12-14T01:56:50+00:00 | No fixed date | This account exits only on days 540 through 904 after a listed halving, at the first eligible quote from 00:00 to 02:00 UTC. The current calendar has no upcoming exit window. |
| BTC-buy-hold | long | 2026-12-08T22:00:18+00:00 | No fixed date | This benchmark has no scheduled exit. A partial sale leaves the position open. |

## Closed trades

| Strategy | Side | Opened (UTC) | Closed (UTC) | Final fill price | Reason | Net P&L |
|---|---|---|---|---:|---|---:|
| OFAC-7-Recovered-v1-80bp | long | 2026-12-12T14:54:35+00:00 | 2026-12-19T17:44:24+00:00 | $46,828.19 | target_change | $-403.98 |
| OFAC-7-Recovered-v1-40bp | long | 2026-12-12T14:54:35+00:00 | 2026-12-19T17:44:24+00:00 | $46,828.19 | target_change | $-326.90 |

## Methodology

A position closes when a fill takes its BTC quantity to zero or reverses direction. A reversal also opens a new position. Partial reductions and posted funding can realize P&L while the position stays open. Exit reviews are conditional. Only observed fills count toward closed trades and win rate. The audit uses average cost, observed marks, a zero risk-free rate and a raw BTC midpoint benchmark. All fills are simulated.

Realized net includes funding and fees allocated to the closed quantity. Unrealized net includes remaining opening fees. Their sum reconciles to total P&L. The entry and final exit prices are the first and last fills of a position. Net P&L includes all intervening fills, fees and funding. MFE and MAE use observed marks and fills. Execution cost versus midpoint is modeled.

Basic ratios require 30 completed daily pairs and 30 elapsed days. HAC7 requires 90 contiguous pairs, HAC30 and the bootstrap interval require 180, and conservative quarter Kelly requires 365. Deflated Sharpe requires a complete trial registry. These statistics do not establish predictive performance.

[Machine-readable audit](analytics.json) · [Fill audit](fills.csv) · [Closed trades](closed_trades.csv)
