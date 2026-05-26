---
name: tushare-alpha-analyzer
description: Query sector rankings, industry momentum velocity, and fund flow data using the Tushare Pro API to identify leading sectors and screen for alpha strength and sector rotation opportunities.
---

# Tushare Alpha Analyzer Skill

Use this skill to query, parse, and analyze market sector rotation, velocity, and industry alpha factors using A-share market data (or Tushare CLI/API).

## Workflow

### 1. Retrieve Sector Rankings (L1/L2)
- Query first-level (L1) and second-level (L2) industry classifications (e.g., Shenwan or CITIC classification).
- Calculate industry return rankings over multiple periods (e.g., 5-day, 20-day, 60-day) to identify top performers and laggards.

### 2. Calculate Sector Velocity and Momentum
- Evaluate the rate of change (velocity) of industry index prices.
- Identify sector rotation: Look for sectors that are moving from the bottom of the ranks towards the top with high velocity (early momentum phase) and avoid sectors showing deceleration in their top-ranked positions.

### 3. Screen for Industry Leaders (Alpha Strengths)
- Within the leading sectors, filter for individual stocks based on:
  - Relative strength index compared to their industry average.
  - Institutional holding changes and major capital inflows/outflows.
  - Price positioning relative to the 20-day and 250-day moving averages.

### 4. Construct Sector Rotation Reports
- Summarize sector rankings, momentum shifts, and leading stock picks.
- Formulate a sector allocation strategy (e.g., overweighting high-momentum early-stage breakout sectors and underweighting fading distribution sectors).
