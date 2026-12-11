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
