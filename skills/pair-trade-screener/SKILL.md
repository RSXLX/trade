---
name: pair-trade-screener
description: Perform correlation, cointegration (Augmented Dickey-Fuller test), and spread analysis on asset pairs to identify candidates for market-neutral statistical arbitrage and mean-reversion trading.
---

# Pair Trade Screener Skill

Use this skill to systematically identify, test, and trade highly correlated asset pairs for statistical arbitrage using quantitative cointegration models.

## Workflow

### 1. Identify Candidate Pairs
- Filter assets from the same industry, sector, or highly correlated economic sectors (e.g., KO vs. PEP, BTC vs. ETH, or highly correlated commodities).
- Run a rolling Pearson correlation coefficient over multiple lookback windows (e.g., 60 days, 180 days, 360 days). Focus on pairs with a correlation coefficient $> 0.85$.

### 2. Test for Cointegration (Augmented Dickey-Fuller Test)
- Run a linear regression to find the hedge ratio $\beta$:
  $$Asset\_A_t = \alpha + \beta \times Asset\_B_t + \epsilon_t$$
- Extract the residuals (spread) $\epsilon_t$:
  $$\text{Spread}_t = Asset\_A_t - (\alpha + \beta \times Asset\_B_t)$$
- Perform the **Augmented Dickey-Fuller (ADF)** test on the residuals.
  - If the ADF p-value is $< 0.05$ (preferably $< 0.01$), reject the null hypothesis of a unit root. This confirms the spread is stationary (cointegrated) and mean-reverting.

### 3. Calculate Z-Scores and Trading Signals
- Calculate the rolling Z-score of the spread:
  $$Z_t = \frac{\text{Spread}_t - \text{Mean}(\text{Spread})}{\text{StdDev}(\text{Spread})}$$
- Define trading thresholds:
  - **Entry Buy (Long Spread)**: Triggered when $Z_t \le -2.0$ (Buy Asset A, Short Asset B).
  - **Entry Sell (Short Spread)**: Triggered when $Z_t \ge 2.0$ (Short Asset A, Buy Asset B).
  - **Exit (Mean Reversion)**: Triggered when $Z_t$ returns to $0.0$.
  - **Hard Stop (Stop-Loss)**: Triggered if $Z_t$ reaches $\pm 3.0$ or $\pm 3.5$ (indicates regime breakout).

### 4. Monitor Spread Halflife
- Calculate the Ornstein-Uhlenbeck process or halflife of mean reversion:
  $$\text{Halflife} = \frac{\ln(2)}{\lambda}$$
  where $\lambda$ is the speed of mean reversion. Ensure the halflife matches your holding period tolerance.
