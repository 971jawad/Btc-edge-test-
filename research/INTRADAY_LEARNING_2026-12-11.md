# Intraday cumulative research register — 2026-12-11

Research only. Frozen strategy files are not modified. No candidate is promoted automatically.

## Evidence carried forward

| Experiment | Result | Consequence for discovery |
|---|---|---|
| August 4h/1h retest short | Fixed stop original-period return -4.81%; remove daily filter -12.66%; remove retest -12.73% at 80bp/side | Keep directional context and retest as candidate components; do not deploy the losing framework. |
| Prediction-market samples | Five-minute Predict.fun and separate synchronized Polymarket sample negative after stress costs | Probability of contract settlement is not a forecast of future underlying price displacement; no substitution of one venue for another. |
| Intraday magnitude ridge | 108 variants, no qualifying shortlist; recent 4h/12h predictions generally below 1.6% round-trip cost hurdle | Measure magnitude and costs; don't optimize directional accuracy alone. |
| Spot/perpetual divergence | 36 variants, no passing candidate | Additional market information alone did not resolve friction; preserve checksum-verified spot data. |
| Hourly candles | 520 candidates, no development shortlist; recent trend-aligned absorption wick gross +1.1075% with asymmetric exit, net CAGR -1.36% | Investigate the combination of entry and path-specific exits, not individual candle names. |
| Fine session candles | 576 candidates, 727488 verified 5m bars, zero missing, no shortlist; both adaptive engines cash | Distinguish small gross informational value from net economic alpha. |
| Fine session gross controls | 5m opening failure +0.0293/+0.0250/+0.0414%; 5m prior-day sweep +0.0528/+0.0231/+0.0134%; 15m opening failure +0.0806/+0.0535/+0.0194%; 15m compression -0.0313/+0.2835/+0.2405% (dev/validation/recent) | Failed auction/sweep have weak recurring gross expectancy; compression is not stable across all periods. All tested doubled-cost results fail. |

## New independent axes

- Entry improvement: compare next-open market reference with fixed pullback limit levels 0.25%, 0.5%, 1%; same 80bp per side, reserve order capital even if unfilled. Require 0.10% penetration and stress at 0.25%; never count touch as actual order-book execution. No favorable take-profit on fill bar.
- Exit: compare time and asymmetric barrier under same signal/entry conditions.
- Long/short: evaluate separately; no assumption of symmetry.
- Adaptive selection: trailing matured daily returns; seven-day embargo; top-down context conditional and bottom-up component competition; flat overnight.
- Separate genuine prospective data and historical retrospective reuse. The same historical windows have been inspected repeatedly; none is untouched.
- Retain 40/80bp legacy cost stress. Any lower cost scenario must be explicitly labeled sensitivity and cannot replace the stress acceptance rule without execution evidence.

## Promotion gate

Positive net growth and alpha in validation and recent windows; sufficient trades; batch Bonferroni and joint block-bootstrap evidence; positive 30-day paired-block lower alpha bound; robust fill stress; independently reproducible original inputs. Full project-level multiple-testing, prospective holdout, actual executable market-depth/queue evidence and sizing still required before calling genuine alpha. No live orders.

## Reproduction

- research/candle_structure_v1.py and candle_structure_v1.json
- research/fine_session_discovery_v1.py and fine_session_summary_v1.json
- research/entry_quality_v1.py (new research; outputs recorded separately)
- research/intraday_magnitude_v1.py and intraday_magnitude_v1.json
- research/cross_market_intraday_v1.py and cross_market_intraday_v1.json

## Component-level evidence added after session and shock research

- Hourly candle matched ablation (research/candle_component_ablation_v1.json): trend confirmation adds +7.92/+2.09/+6.70 bp gross per trade on average (88 matched active pairs; 22 improve in every split). Countertrend restriction subtracts 9.18/5.41/7.58 bp. The reduction in losses from trading less is not evidence of improved signal quality. Holding extension and stop variants are mixed.
- Fine session 576 configurations and entry quality 288 configurations completed, no shortlisted candidates. Deeper passive entries reduced fill rates; penetration stress eroded results. Do not equate a cheaper quote with better expectancy.
- Rare shock 486 configurations completed (research/shock_management_summary_v1.json). Reversal long after a four-hour 4% downward shock, eight-hour hold: recent gross +146.88 bp/trade, 22 entries, net CAGR -0.44%; development gross -0.73 bp, 151 entries; validation gross +39.20 bp, 17 entries. Not a stable edge. Treat extreme-shock long recovery as a new hypothesis, not an approved strategy.
- Shock matched ablation (research/shock_component_ablation_v1.json): delayed confirmation gross deltas +1.89/+16.17/-2.88 bp; incremental flow +0.61/-5.71/-2.16 bp; adaptive management +5.41/-4.80/-2.31 bp; trend gate -8.51/+13.08/-9.08 bp. None stable across all periods. Transfer components conditionally, not as universally beneficial filters.
- New conditional path learning (research/path_discovery_v1.py): predict net payoffs for long/short competing outcomes from prior matured path labels with separate sequence, flow, shock, context and combined estimators. Shrinkage and sample support restrict sparse states. Result must be separately verified; no deployment merely because code exists.

## Component learning discipline

For each changed component, record matched control, trade count, gross expectancy, net expectancy, return/drawdown and out-of-period consistency. Separate signal improvement from exposure reduction. Report conditional transfer failures as well as positive effects. Rank new experiments by mechanism novelty and testability rather than number of parameter combinations. Reserve an untouched future observation window for final promotion; repeated historical evaluation is exploratory.

## Completed conditional path result

- Conditional path workflow 48832652342 succeeded: 288 configurations, 52,395 decision events, 727,488 verified candles. All six feature representations (bottom, top, combined, sequence, flow, shock) made zero entries under the modeled double-cost payoff/support gate in all three evaluation periods. Normal-cost replays deliberately use the same double-cost-selected signals. This is abstention, not evidence of profitable trading or proof that all price-path models fail. The family reality-check result 1.0 is degenerate with zero returns. Source: research/path_discovery_summary_v1.json.
- Shock study: 47 of 486 configurations showed positive gross expectancy and >=20 trades in each historical period; none showed both positive normal-cost CAGR and alpha with >=20 trades in all periods. Treat these as exploratory conditional information, not evidence of net edge. A next independent study should isolate position persistence and realistic marginal turnover costs rather than reuse isolated round trips and the same state discretization.

## Persistence, nonlinear and relative-value evidence

- Completed research workflow 48834513869: 156 configurations; 60,624 hourly futures bars; spot archive has 31 missing hours. Matched policy changes (36 pairs) versus controls: netting improves annualized alpha by 73.01/47.28/44.32 percentage points; persistence vs netting by 33.19/23.03/20.22; incremental vs netting by 18.10/6.03/5.04. These are mostly loss reductions, not standalone edge. Nonlinear forecasting adds zero-cost alpha 6.07/1.15/1.27pp across 72 matched pairs, but decreases doubled-cost alpha 20.76/26.24/16.39pp; extra turnover overwhelms the forecasting advantage.
- 24h linear top-down bidirectional persistence: recent CAGR +4.00%, alpha +7.46%, DD 15.22%, HAC30 1.01, earlier CAGR -21.63% and -0.12%; rejected as stable edge. Nominal cap matched, but actual exposure and time in market differ.
- Premium-triggered pair: 0.1% entry premium, 2023–24 daily-flat CAGR -12.55% vs persistent -1.75% double cost. Other periods inactive under this threshold. Do not confuse a paired spread strategy with naked directional perpetual exposure.
- Completed funding benchmark 48835156902: 16 configurations (includes duplicate always-on cadence controls). Always-hedged equal-BTC spot long/perp short, 25% initial leg notional each: net CAGR +1.73/+3.43/+0.67% in 2020–22/2023–24/2025–26; 30-day bootstrap alpha lower bounds -0.54/+1.14/-0.088 percentage points; no batch-wide screen pass. 30-day funding filter positive CAGR all splits but inferior to always-on. Shorter funding filters generally lose to turnover. Cash attribution reconciled realized funding, basis P&L and both-leg fees. This is longer-hold carry research, not an intraday directional strategy. Missing spot days excluded with retrospective pre-gap flatten; no live collateral or simultaneous fills verified. No deployment.
- Preserve legacy 40/80bp per side stresses, apply costs on BOTH relative-value legs. For future research, compare cost-aware position changes with a matched forecast and distinguish continuous carry from new entries. Avoid assuming periodic funding repeats at previously observed rates.

- Marginal switching study 48835229371 completed after correcting terminal-open index: 54 configurations, 4h/12h review, independent top/bottom/combined state estimates. All 80bp marginal and roundtrip-gated policies remained flat in all periods; greedy controls incurred losses. The same cost-aware policy cannot be called alpha merely for avoiding loss. No qualifying configuration. The next distinct test should seek information with larger conditional magnitude, or independently benchmark realistic execution costs while retaining legacy stress. No frozen edits or trading deployment.

## Nonlinear-policy interaction and cross-asset extension
- Matched model-type analysis (research/nonlinear_policy_interaction_v1.json, nine pairs per horizon/policy) shows 4h nonlinear netted net alpha deltas -39.56/-50.80/-31.10pp; persistent -16.07/-16.55/-11.28pp; incremental -19.25/-30.97/-20.97pp. 24h netted +3.48/-3.18/+2.46pp, persistent -0.10/-4.10/-4.43pp, incremental -3.35/-5.76/+0.07pp. Four-hour persistent zero-fee alpha improved +8.38/+4.25/+1.21pp but increased turnover erased gains. No stable incremental net nonlinear edge. Equal-weight matched effects descriptive, not independent significance; zero-fee results include funding. Favor horizon-policy compatibility, not unrestricted model complexity.
- Implemented independent cross-asset transition research (research/cross_asset_transition_v1.py; workflow 48836057715). BTC-only controls versus ETH/BNB lagged returns, rolling beta residuals and flow, volatility transitions, trailing settled funding features; separate top and bottom engines plus equal blend. Same 25% nominal cap, netted/persistent/incremental control, separate long/short. Hybrid fixed 50/50 initial capital with independent carry sleeve and matched directional+cash control; no daily rebalancing. March 2020 onward common cross-asset archive scope, monthly checksum manifests; no current or future rates in features. 0/40/80bp each side; monthly 2y refit, nonoverlap label spacing and 7d+horizon embargo. No trading deployment unless validated; execution and final result must be checked separately.

## Completed cross-asset extension and positive-evidence prioritization

- Cross-asset workflow 48836057715 completed successfully: 218 configurations; only always-hedged carry had both positive CAGR and alpha in every split, no statistical passes. ETH and BNB archive warm-up intentionally excluded 1,440 hours each; BTC spot archive missing 31 hours; eligible common feature observations 58,463. All evaluated 24h model representations had negative out-of-sample R² versus zero-return forecast. This argues against treating complex predictors as standalone directional alpha.
- Matched 18-pair component effects (annualized net alpha deltas, percentage points, dev/validation/recent): cross-asset features -3.21/-6.11/-8.27; volatility transitions -2.01/+3.01/-3.20; funding features +3.41/+3.39/-1.05; joint features +2.87/-3.62/-6.85; nonlinear full vs linear full +26.45/+5.84/+14.39; separate top/bottom blend vs full nonlinear +16.02/+16.40/+10.85. The latter two improved net outcomes mainly by reducing turnover; standalone absolute directional returns remain weak. Do not force predictive features onto positive structural or carry mechanisms.
- Positive structural research from structural_factorial_v1.json: trend/asymmetry long with calendar short, trend/asymmetry long with calendar+trend short, and calendar long/short all had positive annualized return and alpha in three retrospective segments. Early drawdowns and historical selection remain material. Original daily results use synthetic short funding, so independently replay actual archived futures rates rather than quote these as deployable.
- New focused study positive_component_hybrid_v1.py (workflow 48837136707) isolates structural long and short contributions, optional volatility scaling, optional 4h confirmation and independent 50/50 carry/cash controls. Fixed cash split, historical observed funding, fee on both carry legs. 1,404-trial Bonferroni floor is not full project multiplicity. Reused history remains exploratory; no changes to frozen strategies and no deployment before independent promotion.

- Focused positive-component workflow 48837136707 completed successfully: 29 configurations on common 2020-08-01–2022-12-25, 2023-01-08–2024-12-25, 2025-01-08–2026-11-30 evaluation intervals. Only carry positive CAGR and alpha all three, no passes. Trend/asymmetry long + calendar short base CAGR +18.85/+21.03/+5.76%, alpha +15.73/-6.93/+4.82%; adding 50% independent carry sleeve yields CAGR +10.40/+11.71/+3.25%, alpha +8.52/-3.77/+2.70%, daily max DD 16.71/11.19/4.07%, positive seven-day blocks 59.52/70.87/69.70%. Matched half directional + half cash yields CAGR +9.99/+11.00/+2.92%, DD 17.18/11.89/4.55%, weekly positives 40.48/29.13/37.37%; carry increment genuine modeled contribution versus idle cash, not sufficient statistical alpha. Carry alone with daily drift cap CAGR +0.93/+1.58/+0.67%. Volatility reduction lowered structural development DD but not uniformly later; four-hour confirmation did not consistently improve. Calendar-only strategy was fragile in recent period. Earlier structural factorial periods and funding assumptions differed; current replay is not a reproduction of frozen UDS. All candidates fail 1,404-trial minimum Bonferroni screen; reused history and broader multiplicity prevent promotion. Retain independent carry and structural risk gating as research components; do not add failing intraday timing indiscriminately. Data gap exclusion ahead of missing days and unverified collateral/fills remain limitations. Full results research/positive_component_hybrid_v1.json.
