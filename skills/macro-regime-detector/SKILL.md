---
name: macro-regime-detector
description: Analyze economic calendars, volatility indicators, and cross-asset correlations to identify macro market regimes (inflation expansion, recession risk, risk-on/risk-off sentiment) and suggest appropriate asset allocation profiles.
---

# Macro Regime Detector Skill

Use this skill to determine the prevailing macroeconomic regime, identify structural transitions in market posture, and establish an optimal asset allocation baseline.

## Workflow

### 1. Evaluate Volatility Regimes
- Analyze key volatility metrics (e.g., VIX for equities, GVZ for gold, OVX for oil).
- Categorize the current environment:
  - **Low Volatility (< 15 VIX)**: Bullish expansion, accumulation, carry trade friendly.
  - **Moderate Volatility (15-25 VIX)**: Normal healthy market pullback or transitional zone.
  - **High Volatility (> 25 VIX)**: Panic, distribution, risk-off dominance. Use cash preservation or hedging.

### 2. Map Cross-Asset Correlations & Yield Curves
- Inspect the US 10-Year Treasury Yield and the yield spread (10Y - 2Y). Check if the curve is inverted (recession signal) or steepening (reflation signal).
- Check the US Dollar Index (DXY) momentum. A rising DXY acts as a global liquidity drain, which typically headwinds equities and commodities.
- Track the Gold/Copper ratio to evaluate industrial demand versus safe-haven accumulation.

### 3. Assess Credit Spreads and Liquidity
- Analyze the High-Yield Corporate Bond Spread (e.g., HYG vs. IEF). Widening credit spreads suggest rising default risks and precede market corrections.
- Review Central Bank liquidity indicators (balance sheet expansion/contraction, rate hike/cut cycles).

### 4. Categorize Market Regime & Allocation Posture
- Synthesize findings into one of the four quadrants:
  1. **Reflation/Expansion (Risk-On)**: Equities, High-Beta Cryptos, Commodities favored. High risk tolerance.
  2. **Stagflation/Inflation (Defensive Real Assets)**: Commodities, Gold, Energy, Short-duration bonds. Avoid high-multiple growth equities.
  3. **Deflation/Recession (Risk-Off/Safe Haven)**: Cash, Long-duration Government Treasuries, Defensive Staples, Utilities. Low risk tolerance.
  4. **Stagnation/Consolidation**: Focus on range-bound trading strategies, income generation, and market-neutral structures.
