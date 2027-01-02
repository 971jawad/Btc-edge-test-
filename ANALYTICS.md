# Paper performance and reconciliation

Quote timestamp: 2027-01-02T15:25:43+00:00

Accounts: 24; fills: 28; closed trades: 10; reconciled: True

| Strategy | Net P&L | Realized net | Unrealized net | Closed | Win rate | PF | Reconciled |
|---|---:|---:|---:|---:|---:|---:|---|
| CA-LS25-R10 | -151.54 | -151.54 | 0.00 | 1 | 0.0% | 0.00 | True |
| CA-LS25-R10-normal | -131.17 | -131.17 | 0.00 | 1 | 0.0% | 0.00 | True |
| CA-LS25-no-band | -151.54 | -151.54 | 0.00 | 1 | 0.0% | 0.00 | True |
| ETX-1-quote-challenger | -11.26 | -11.26 | 0.00 | 1 | 0.0% | 0.00 | True |
| WCO-7-price-challenger | -151.54 | -151.54 | 0.00 | 1 | 0.0% | 0.00 | True |
| ARM50 | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| Cycle50 | -326.22 | 0.00 | -326.22 | 0 | — | — | True |
| Short25-calendar | -151.54 | -151.54 | 0.00 | 1 | 0.0% | 0.00 | True |
| BTC-buy-hold | -294.74 | 3.14 | -297.88 | 0 | — | — | True |
| Cash | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| OFREV-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-20bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-40bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-v3-100bp | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-cycle | -113.44 | 0.00 | -113.44 | 0 | — | — | True |
| BACM-cycle-macro | 0.00 | 0.00 | 0.00 | 0 | — | — | True |
| BACM-halving | -231.21 | 0.00 | -231.21 | 0 | — | — | True |
| BACM-buy-hold | -231.21 | 0.00 | -231.21 | 0 | — | — | True |
| UDS-LS25-Recovered-v1-40bp | -428.72 | -128.41 | -300.31 | 1 | 0.0% | 0.00 | True |
| UDS-LS25-Recovered-v1-80bp | -467.33 | -148.61 | -318.72 | 1 | 0.0% | 0.00 | True |
| OFAC-7-Recovered-v1-40bp | -806.71 | -326.90 | -479.81 | 1 | 0.0% | 0.00 | True |
| OFAC-7-Recovered-v1-80bp | -916.16 | -403.98 | -512.18 | 1 | 0.0% | 0.00 | True |

## Open positions and exit reviews

9 open positions and 15 cash accounts. Review times are UTC. The trade history changes only when the strategy records a fill.

| Strategy | Side | Opened (UTC) | Review (UTC) | Exit rule |
|---|---|---|---|---|
| OFAC-7-Recovered-v1-40bp | long | 2026-12-29T09:43:57+00:00 | 2027-01-05T09:43:57+00:00 | The hold lasts seven days from the observed signal. The first valid quote at or after expiry closes the long unless a fresh signal renews the hold. |
| OFAC-7-Recovered-v1-80bp | long | 2026-12-29T09:43:57+00:00 | 2027-01-05T09:43:57+00:00 | The hold lasts seven days from the observed signal. The first valid quote at or after expiry closes the long unless a fresh signal renews the hold. |
| BACM-buy-hold | long | 2026-12-14T01:56:50+00:00 | No fixed date | This benchmark has no scheduled exit. A partial sale leaves the position open. |
| BACM-cycle | long | 2027-01-02T00:46:50+00:00 | No fixed date | The first eligible quote from 00:00 to 02:00 UTC closes the position if the daily target falls to zero. A missed window rolls to the next day. |
| BACM-halving | long | 2026-12-14T01:56:50+00:00 | No fixed date | This account exits only on days 540 through 904 after a listed halving, at the first eligible quote from 00:00 to 02:00 UTC. The current calendar has no upcoming exit window. |
| BTC-buy-hold | long | 2026-12-08T22:00:18+00:00 | No fixed date | This benchmark has no scheduled exit. A partial sale leaves the position open. |
| Cycle50 | long | 2027-01-01T02:13:03+00:00 | No fixed date | The position closes when the target goes to cash or reverses direction. A change in size alone keeps it open. |
| UDS-LS25-Recovered-v1-40bp | long | 2027-01-01T02:13:26+00:00 | No fixed date | The position closes when the target goes to cash or reverses direction. A change in size alone keeps it open. |
| UDS-LS25-Recovered-v1-80bp | long | 2027-01-01T02:13:26+00:00 | No fixed date | The position closes when the target goes to cash or reverses direction. A change in size alone keeps it open. |

## Closed trades

| Strategy | Side | Opened (UTC) | Closed (UTC) | Final fill price | Reason | Net P&L |
|---|---|---|---|---:|---|---:|
| ETX-1-quote-challenger | short | 2026-12-09T22:03:05+00:00 | 2027-01-01T18:55:40+00:00 | $49,057.50 | observed_limit | $-11.26 |
| UDS-LS25-Recovered-v1-80bp | short | 2026-12-08T22:17:24+00:00 | 2027-01-01T02:13:26+00:00 | $49,183.63 | target_change | $-148.61 |
| UDS-LS25-Recovered-v1-40bp | short | 2026-12-08T22:17:24+00:00 | 2027-01-01T02:13:26+00:00 | $49,183.63 | target_change | $-128.41 |
| Short25-calendar | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T02:13:03+00:00 | $49,180.46 | target_change | $-151.54 |
| WCO-7-price-challenger | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T02:13:03+00:00 | $49,180.46 | target_change | $-151.54 |
| CA-LS25-no-band | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T02:13:03+00:00 | $49,180.46 | target_change | $-151.54 |
| CA-LS25-R10-normal | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T02:13:03+00:00 | $49,180.46 | target_change | $-131.17 |
| CA-LS25-R10 | short | 2026-12-08T22:00:18+00:00 | 2027-01-01T02:13:03+00:00 | $49,180.46 | target_change | $-151.54 |
| OFAC-7-Recovered-v1-80bp | long | 2026-12-12T14:54:35+00:00 | 2026-12-19T17:44:24+00:00 | $46,828.19 | target_change | $-403.98 |
| OFAC-7-Recovered-v1-40bp | long | 2026-12-12T14:54:35+00:00 | 2026-12-19T17:44:24+00:00 | $46,828.19 | target_change | $-326.90 |

## Methodology

A position closes when a fill takes its BTC quantity to zero or reverses direction. A reversal also opens a new position. Partial reductions and posted funding can realize P&L while the position stays open. Exit reviews are conditional. Only observed fills count toward closed trades and win rate. The audit uses average cost, observed marks, a zero risk-free rate and a raw BTC midpoint benchmark. All fills are simulated.

Realized net includes funding and fees allocated to the closed quantity. Unrealized net includes remaining opening fees. Their sum reconciles to total P&L. The entry and final exit prices are the first and last fills of a position. Net P&L includes all intervening fills, fees and funding. MFE and MAE use observed marks and fills. Execution cost versus midpoint is modeled.

Basic ratios require 30 completed daily pairs and 30 elapsed days. HAC7 requires 90 contiguous pairs, HAC30 and the bootstrap interval require 180, and conservative quarter Kelly requires 365. Deflated Sharpe requires a complete trial registry. These statistics do not establish predictive performance.

[Machine-readable audit](analytics.json) · [Fill audit](fills.csv) · [Closed trades](closed_trades.csv)
