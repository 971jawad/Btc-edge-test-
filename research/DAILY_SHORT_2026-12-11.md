# BTC daily short test — recovered August research

Data: stored state.json blob 4281d01b6379241c62b4f86553d4ae0dd325f13f, daily OHLC from 2011-08-18 to 2026-12-10. Historical replay only. Original 4h/1h strategy is NOT reproduced because intraday inputs are missing.

Compare always short, previous down close, and previous down close below its 20-day SMA. Enter next daily open; TP 1.5%, stop 2%, otherwise exit at close. If both hit, stop first. Cost stress: 80bp each side plus 3bp daily funding proxy (not actual futures financing). 100% notional for a hypothetical single-day paper position, no leverage beyond one times equity. Compounding is illustrative and does not establish executable shortability. Periods overlap and are descriptive; no holdout claim.

| Sample | Model | Entries | Mean gross | Mean net | Net win rate | Compounded net | Max close DD | Both levels touched |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | always-short | 5092 | -0.32% | -1.95% | 0.00% | -100.00% | 100.00% | 782 |
| all | prior-down | 2422 | -0.35% | -1.98% | 0.00% | -100.00% | 100.00% | 417 |
| all | prior-down-below-SMA20 | 1399 | -0.38% | -2.01% | 0.00% | -100.00% | 100.00% | 264 |
| since2020 | always-short | 2536 | -0.24% | -1.87% | 0.00% | -100.00% | 100.00% | 302 |
| since2020 | prior-down | 1248 | -0.30% | -1.94% | 0.00% | -100.00% | 100.00% | 163 |
| since2020 | prior-down-below-SMA20 | 724 | -0.31% | -1.94% | 0.00% | -100.00% | 100.00% | 97 |
| last150 | always-short | 150 | 0.05% | -1.57% | 0.00% | -90.89% | 90.89% | 6 |
| last150 | prior-down | 76 | 0.04% | -1.59% | 0.00% | -70.71% | 70.71% | 3 |
| last150 | prior-down-below-SMA20 | 50 | -0.08% | -1.71% | 0.00% | -57.92% | 57.92% | 3 |

Reject this particular doubled-cost TP/SL mechanism: gross winning target of 1.5% cannot cover 80bp each side plus funding; realized modeled net positive trade is mathematically impossible with these exit rules. This does not reject a different intraday edge with lower costs or different exit structure. The original intraday rules remain distinct.
