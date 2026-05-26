# Prediction Market Strategy Sandbox

Welcome to the **Prediction Market Strategy Sandbox**! This is a quantitative research, simulation, and backtesting framework designed specifically for prediction markets such as **Polymarket** and **Kalshi**. 

Unlike traditional financial assets (equities, forex, crypto spot/futures), assets in prediction markets trade as binary options representing the probability of real-world events. This sandbox provides custom-built tools to research, design, and simulate quantitative strategies under these unique mechanics.

---

## 💡 Mathematical Foundations of Prediction Markets

### 1. Binary Contract Mechanics
A typical prediction market contract offers a payout based on a binary outcome (e.g., "Will Candidate A win the election?").
- **YES shares** settle at **$1.00** if the event occurs, and **$0.00** if it does not.
- **NO shares** settle at **$1.00** if the event does *not* occur, and **$0.00** if it does.
- At any point before resolution, the market price of a YES share ($P_{Yes}$) and a NO share ($P_{No}$) represent the market's consensus probability of the event. In a frictionless market:
  $$P_{Yes} + P_{No} = 1.00$$
- Shorting a contract is functionally equivalent to buying the opposite outcome. If you believe the event *won't* happen, you buy NO shares rather than shorting YES.

### 2. Kelly Criterion for Position Sizing
When trading on a probability discrepancy, we compare our private model's estimated probability $p$ against the market's consensus probability (current price) $q$. If $p > q$, we have an "edge" and buy YES.
The optimal fraction $f^*$ of your bankroll to allocate is given by the **Kelly Criterion for binary bets**:
$$f^* = \frac{p \cdot b - (1 - p)}{b} = p - \frac{1 - p}{b}$$
Where:
- $p$ is the true probability of winning (our model's estimate).
- $b$ is the net odds received on the bet (i.e., payout per dollar risked minus 1).
  Since we buy at price $q$, a winning bet pays $\$1.00$ on an investment of $q$. The net profit is $1 - q$ per $q$ invested, so:
  $$b = \frac{1 - q}{q}$$
Substituting $b$ back into the formula gives:
$$f^* = \frac{p - q}{1 - q}$$
To manage volatility and model uncertainty, quants typically use **Fractional Kelly** (e.g., Half-Kelly $0.5 \cdot f^*$ or Quarter-Kelly $0.25 \cdot f^*$).

### 3. Cross-Market Arbitrage
If the same event is listed on two different platforms with differing prices $P_1(Yes)$ and $P_2(No)$, an arbitrage opportunity exists if:
$$P_1(Yes) + P_2(No) < 1.00$$
By buying $N$ YES shares on Market 1 and $N$ NO shares on Market 2, we spend $N \cdot (P_1(Yes) + P_2(No))$. No matter the outcome, one of our contracts will resolve to $\$1.00$ and the other to $\$0.00$, yielding exactly $\$1.00$ per pair.
The risk-free profit per contract pair is:
$$\text{Profit} = 1.00 - (P_1(Yes) + P_2(No)) - \text{fees}$$

### 4. Market Making & Inventory Management
Market makers provide liquidity by posting limit bids and asks. In prediction markets, a market maker must manage the **inventory risk** of holding too many toxic YES or NO shares.
We adapt the **Avellaneda-Stoikov** framework:
- If our current inventory $I$ of YES shares is high, we are exposed to the event actually happening (or not happening).
- To skew our inventory back to neutral, we lower our bid price for YES (to attract fewer buys) and lower our ask price for YES (to encourage sells/exits), effectively shifting our quotes.
- If $P_{mid}$ is the consensus probability:
  $$P_{bid} = P_{mid} - \frac{\text{spread}}{2} - \gamma \cdot I$$
  $$P_{ask} = P_{mid} + \frac{\text{spread}}{2} - \gamma \cdot I$$
  Where $\gamma$ is the inventory risk aversion parameter and $I$ is our net YES positions.

---

## 📂 Sandbox Directory Structure

- `core/`
  - `backtester.py`: Specialized simulator tracking binary positions, cash, and final $1.00/$0.00 resolutions.
  - `clients.py`: Reference code and explanation for Polymarket and Kalshi APIs.
- `strategies/`
  - `base.py`: Abstract base class for prediction market strategies.
  - `consensus_arbitrage.py`: Kelly-criterion model discrepancy trader.
  - `cross_market_arb.py`: Simultaneous two-market risk-free arbitrageur.
  - `market_maker.py`: Inventory-skewing market maker.
- `scenarios.py`: Generators for synthetic market data (Elections, Live Sports, and Discrepant Rate Decisions).
- `run_simulation.py`: The entry point script to run simulations and compare strategies.

---

## 🚀 Running the Sandbox

You can run the entire simulation suite using `uv` (which will automatically resolve dependencies like `pandas`, `numpy`, and `matplotlib` on the fly without installing them globally):

```bash
uv run run_simulation.py
```

This will run all three strategies across various scenarios, print a performance leaderboard, and save beautiful comparison plots to the `analysis_outputs/` directory.
