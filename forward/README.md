# Twelve forward paper books

[Live report](results/README.md) · [Time-stamped observations](results/observations.ndjson) · [Runner](../.github/workflows/forward-research.yml)

Each independent $10,000 book starts flat. No broker connections or real orders. Old returns and positions are excluded. R1 assumptions below are new and cannot verify historical performance. No selection or retuning from forward observations. Observe every half-hour on a best-effort schedule. Missed observations are never backfilled. Compare results only over matched timestamps. Equity includes open P&L at midpoint. Drawdown is sampled and may miss intrabar losses. Fills count changes in units, including rebalances. Book numbers below match the zero-based log.

## Bitcoin

Bitstamp completed daily closes from the existing paper collector. Each daily rule acts on the first valid observation per UTC day. Three-clock long permission uses calendar year modulo four other than two, halving age outside days 540–904 since April 2024, and a veto after day 540 when at least 20% below a peak younger than 364 days. Review the halving calendar before 2028. Bear shorts require calendar year modulo four equal to two and a close below the ten-day average. Trend means close above the 90-day average. Vol sizing divides target by annualized 30-day population log volatility floored at 5%, capped at full exposure.

|ID|Test|Forward rule|
|---|---|---|
|0|Cycle + Shorts R1|Full permitted long or bear short|
|1|Cycle + trend + shorts + volatility R1|Trend-filtered long or bear short at 35% volatility|
|2|UDS-LS25 recovered mirror|Follow the existing recovered 40bp account target with 5 point drift band|
|3|Trend + selective rebalancing R1|Trend-filtered long at 35% volatility with 5 point band|
|4|Reduced long/short R1|75% of book 1 target|
|5|Trend 25% volatility R1|Trend-filtered long at 25% volatility|
|6|Conservative trend R1|Book 5 with 5 point band|
|7|CAH-50 hourly proxy R1|Half long when permitted and last completed hourly close above 90-hour average and 30-hour momentum positive. 15 point band. Original hybrid trigger unknown|
|8|CA-LS25 reconstruction mirror|Follow existing no-band target changes at 80bp|

Mirrors read signal targets younger than three hours from the same UTC day. They have separate execution times and balances. A stale source suspends new decisions. Bitcoin uses live bid/ask plus 40bp per side except book 8, and 3bp/day modeled short funding. Spot short simulation omits basis, liquidation, margin and depth.

## Gold

Dukascopy bid M30 intersection of XAUUSD, EURUSD and USA500.IDX/USD. This is a feed variant of the FTMO research. First eligible decision after 482 completed common bars, then every 48 common bars for books 9 and 10. Skip missed decision slots. Features end at execution index minus two. Standardize each 48-bar log return by 480-bar RMS log return times sqrt(48). Direction is zero inside absolute score 0.5. Expansion requires median 48/480 RMS ratio at least 1.15.

* 9 XRM48 R1 uses gold score less mean of the two outside scores.
* 10 HYBRID-EQUAL48 DK1 uses the frozen signal, equal parts relative direction, own direction during expansion, and direction of the average of gold and outside mean during expansion. Only gold is traded.
* 11 DTM48 R1 uses own score with absolute raw momentum above twice modeled round-trip cost. Hold 48 common bars, exit at first available observation thereafter and wait one bar. No Kelly.

Gold uses observed bid/ask plus 4bp per side. Calendar financing approximates $0.9503 per long ounce and $0.054 per short ounce per UTC day. Broker rollover, actual slippage and publication timing are unverified. Weekend or session gaps may leave the last equity stale. These are separate research books. No automatic promotion.
