# Forex trading guide

A reference for you. The model does not read this file; it learns from price data.

## Basics
- A pair prices the first currency in the second. USDJPY is yen per dollar. XAUUSD is dollars per ounce of gold.
- Bid is where you sell, ask is where you buy. The difference is the spread, a cost on every trade.
- Pip: 0.01 on USDJPY, 0.0001 on most pairs. Gold moves are usually quoted in dollars.
- A standard lot is 100,000 units of currency, or usually 100 ounces of gold. So 0.01 lot of gold gains or loses about $1 per $1 move.
- Leverage enlarges losses as much as gains. Margin is the deposit held.
- Swap is the charge or credit for holding overnight.

## Sessions (Nairobi time, northern winter)
- Tokyo: about 03:00 to 12:00. Active for yen.
- London: about 11:00 to 20:00.
- New York: about 16:00 to 01:00.
- London and New York overlap, 16:00 to 20:00, is usually the busiest. Holidays and the daily rollover are thin, with wide spreads.

## Orders
- Market: now. Limit: at a better price. Stop: after price moves through a level.
- Stop loss limits a loss but can slip in fast markets. Take profit closes in profit.

## Market structure
- Uptrend: higher highs and higher lows. Downtrend: lower highs and lower lows. Otherwise a range.
- BOS: a close beyond the last swing in the trend's direction.
- CHoCH: a close beyond a swing against the trend, a possible turn.
- Liquidity sweep: price pokes past a swing and closes back inside.
- Supply and demand zones: where a strong move began. Price may react there, or go straight through.
- Fair value gap: a three-candle gap left by a fast move.
- Support and resistance are areas, not exact lines.

## Candles
- Each shows open, high, low, close. Long wicks show rejection. Engulfing candles show a shift. A forming candle can change completely before it closes.

## Order flow
- Spot forex has no central exchange, so there is no complete volume or order book. Tick volume and uptick/downtick counts are estimates.

## What moves prices
- Interest rates and what markets expect next from the Fed, Bank of Japan and others.
- Inflation (CPI, PCE), jobs (US payrolls, usually the first Friday), GDP, surveys.
- Risk mood, war, politics, intervention (Japan has bought yen before).
- Gold often rises when real US yields or the dollar fall, and in times of fear. Central bank buying matters.
- USDJPY often follows the gap between US and Japanese yields.

## Options measures
- Delta: change in option value per move in the asset. Gamma: change in delta.
- Vega: sensitivity to volatility. Theta: time decay.
- IV: the movement the option price implies. Skew: difference in IV between puts and calls.
- Gamma exposure estimates rest on guesses about who holds the options.

## Risk
- R is the amount risked on a trade.
- Position size = money risked / (stop distance x value per unit).
- Expectancy = win rate x average win - loss rate x average loss, after costs.
- Losing 50% needs a 100% gain to recover.
- Many traders risk 1% or less. At 5%, ten losses in a row cost about 40%.
- Correlated trades add up to one bigger bet.

## Testing a system
- Judge it on data it has never seen, with spread, swap and slippage.
- Watch for look-ahead, overfitting, too few trades and overlapping samples.
- Demo results can be better than real fills.

## Habits
- Plan entry, stop and target before trading. Do not chase losses or move a stop further away.
- Keep a journal. No method wins always, and many retail traders lose money.
