from prediction_market_sandbox.strategies.base import PredictionMarketStrategyBase
from prediction_market_sandbox.core.backtester import BinaryContractBacktester
from typing import Dict, Any

class ConsensusArbitrageStrategy(PredictionMarketStrategyBase):
    """
    Consensus Arbitrage Strategy (Model-vs-Market).
    Compares the current market price (consensus probability) against an external
    forecasting model's "true" probability.
    Uses the Kelly Criterion to size positions.
    """
    def __init__(self, market_id: str, venue: str = "polymarket", kelly_fraction: float = 0.25, min_edge: float = 0.03):
        super().__init__(name="ConsensusArbitrage")
        self.market_id = market_id
        self.venue = venue
        self.kelly_fraction = kelly_fraction  # Fractional Kelly to mitigate model risk (e.g. 0.25 = Quarter-Kelly)
        self.min_edge = min_edge              # Minimum edge required to trade (covers spread and fees)

    def next_tick(self, timestamp: Any, market_state: Dict[str, Any], backtester: BinaryContractBacktester):
        # 1. Fetch current market prices
        market_venues = market_state.get("markets", {}).get(self.market_id, {})
        if self.venue not in market_venues:
            return

        prices = market_venues[self.venue]
        q_yes = prices.get("YES")
        q_no = prices.get("NO")

        if q_yes is None or q_no is None:
            return

        # 2. Fetch the external forecasting model's true probability
        p_yes = market_state.get("signals", {}).get("true_probability")
        if p_yes is None:
            return
        
        p_no = 1.0 - p_yes

        # 3. Fetch current positions
        pos_yes = backtester.get_position(self.market_id, "YES")
        pos_no = backtester.get_position(self.market_id, "NO")
        
        qty_yes = pos_yes["quantity"]
        qty_no = pos_no["quantity"]

        # Calculate current portfolio Net Asset Value (NAV)
        current_prices = {self.market_id: {"YES": q_yes, "NO": q_no}}
        nav = backtester.get_portfolio_value(current_prices)

        # --- EVALUATE YES POSITION ---
        edge_yes = p_yes - q_yes
        if edge_yes > self.min_edge:
            # We have a positive edge to buy YES
            # Kelly formula for YES: f* = (p_yes - q_yes) / (1 - q_yes)
            f_star = edge_yes / (1.0 - q_yes)
            target_fraction = min(f_star * self.kelly_fraction, 0.5)  # Cap single position at 50% bankroll
            target_cash = target_fraction * nav
            current_value = qty_yes * q_yes

            # Rebalance / Buy if we are under-allocated
            if target_cash > current_value:
                cash_to_spend = target_cash - current_value
                buy_qty = cash_to_spend / q_yes
                backtester.buy(timestamp, self.market_id, "YES", q_yes, buy_qty)
                
            # If we hold NO, exit it since edge is now in YES
            if qty_no > 0:
                backtester.sell(timestamp, self.market_id, "NO", q_no, qty_no)

        # --- EVALUATE NO POSITION ---
        elif (p_no - q_no) > self.min_edge:
            # We have a positive edge to buy NO (since market YES is overvalued, market NO is undervalued)
            edge_no = p_no - q_no
            # Kelly formula for NO: f* = (p_no - q_no) / (1 - q_no)
            f_star_no = edge_no / (1.0 - q_no)
            target_fraction = min(f_star_no * self.kelly_fraction, 0.5) # Cap single position at 50% bankroll
            target_cash = target_fraction * nav
            current_value = qty_no * q_no

            # Rebalance / Buy if we are under-allocated
            if target_cash > current_value:
                cash_to_spend = target_cash - current_value
                buy_qty = cash_to_spend / q_no
                backtester.buy(timestamp, self.market_id, "NO", q_no, buy_qty)

            # If we hold YES, exit it since edge is now in NO
            if qty_yes > 0:
                backtester.sell(timestamp, self.market_id, "YES", q_yes, qty_yes)

        # --- NO EDGE REGIME ---
        else:
            # The discrepancy is too small or negative. Exit positions to capture profits or cut losses.
            if qty_yes > 0 and edge_yes < 0.0:  # Exit YES if edge becomes negative
                backtester.sell(timestamp, self.market_id, "YES", q_yes, qty_yes)
            if qty_no > 0 and (p_no - q_no) < 0.0:  # Exit NO if edge becomes negative
                backtester.sell(timestamp, self.market_id, "NO", q_no, qty_no)
