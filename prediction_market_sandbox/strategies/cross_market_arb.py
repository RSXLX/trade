from prediction_market_sandbox.strategies.base import PredictionMarketStrategyBase
from prediction_market_sandbox.core.backtester import BinaryContractBacktester
from typing import Dict, Any

class CrossMarketArbStrategy(PredictionMarketStrategyBase):
    """
    Cross-Market Arbitrage Strategy.
    Monitors equivalent contracts on two different venues (e.g., Polymarket vs Kalshi).
    Exploits situations where:
       Price_VenueA(YES) + Price_VenueB(NO) < 1.00 - transaction_costs
    By buying YES on Venue A and NO on Venue B, we lock in a risk-free $1.00 payoff
    per pair upon final event resolution.
    """
    def __init__(self, market_id: str, venue_a: str = "polymarket", venue_b: str = "kalshi", min_profit_margin: float = 0.03):
        super().__init__(name="CrossMarketArb")
        self.market_id = market_id
        self.venue_a = venue_a
        self.venue_b = venue_b
        
        # Minimum arb profit margin (e.g., 0.03 means we buy YES + NO for <= $0.97, locking in >= 3% net return)
        self.min_profit_margin = min_profit_margin

    def next_tick(self, timestamp: Any, market_state: Dict[str, Any], backtester: BinaryContractBacktester):
        market_venues = market_state.get("markets", {}).get(self.market_id, {})
        
        # Ensure we have price feeds for both venues
        if self.venue_a not in market_venues or self.venue_b not in market_venues:
            return

        prices_a = market_venues[self.venue_a]
        prices_b = market_venues[self.venue_b]

        yes_a, no_a = prices_a.get("YES"), prices_a.get("NO")
        yes_b, no_b = prices_b.get("YES"), prices_b.get("NO")

        if any(p is None for p in [yes_a, no_a, yes_b, no_b]):
            return

        # Arbitrage Combo 1: Buy YES on Venue A and NO on Venue B
        cost_combo1 = yes_a + no_b
        # Arbitrage Combo 2: Buy YES on Venue B and NO on Venue A
        cost_combo2 = yes_b + no_a

        max_allowed_cost = 1.00 - self.min_profit_margin - (2 * backtester.fee_rate)

        # We execute the arbitrage by treating the venues as separate backtester markets
        market_id_a = f"{self.market_id}_{self.venue_a}"
        market_id_b = f"{self.market_id}_{self.venue_b}"

        # Get current positions
        qty_yes_a = backtester.get_position(market_id_a, "YES")["quantity"]
        qty_no_b = backtester.get_position(market_id_b, "NO")["quantity"]
        
        qty_yes_b = backtester.get_position(market_id_b, "YES")["quantity"]
        qty_no_a = backtester.get_position(market_id_a, "NO")["quantity"]

        # Calculate current portfolio NAV
        current_prices = {
            market_id_a: {"YES": yes_a, "NO": no_a},
            market_id_b: {"YES": yes_b, "NO": no_b}
        }
        nav = backtester.get_portfolio_value(current_prices)

        # Allocate a maximum of 15% of bankroll per arbitrage entry to avoid single-event risk
        max_arb_allocation = 0.15 * nav

        if cost_combo1 <= max_allowed_cost:
            # Combo 1 is profitable!
            # Check how much cash we have
            available_cash = backtester.cash
            spend = min(available_cash, max_arb_allocation)

            if spend > 10.0: # Minimum trade threshold
                # Equal allocation: we want to buy N shares of YES on A and N shares of NO on B
                # Cost per pair = yes_a + no_b. Plus fees: (yes_a + no_b) * (1 + fee_rate)
                cost_per_pair = cost_combo1 * (1.0 + backtester.fee_rate)
                quantity = spend / cost_per_pair
                
                # Execute simultaneous buys
                success_yes = backtester.buy(timestamp, market_id_a, "YES", yes_a, quantity)
                success_no = backtester.buy(timestamp, market_id_b, "NO", no_b, quantity)

        elif cost_combo2 <= max_allowed_cost:
            # Combo 2 is profitable!
            available_cash = backtester.cash
            spend = min(available_cash, max_arb_allocation)

            if spend > 10.0:
                cost_per_pair = cost_combo2 * (1.0 + backtester.fee_rate)
                quantity = spend / cost_per_pair
                
                # Execute simultaneous buys
                success_yes = backtester.buy(timestamp, market_id_b, "YES", yes_b, quantity)
                success_no = backtester.buy(timestamp, market_id_a, "NO", no_a, quantity)
