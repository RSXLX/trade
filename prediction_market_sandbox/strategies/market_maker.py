from prediction_market_sandbox.strategies.base import PredictionMarketStrategyBase
from prediction_market_sandbox.core.backtester import BinaryContractBacktester
from typing import Dict, Any
import numpy as np

class PredictionMarketMaker(PredictionMarketStrategyBase):
    """
    Inventory-skewed Market Maker for prediction markets.
    Quotes two-sided bids and asks around the consensus probability.
    Uses inventory skew (similar to Avellaneda-Stoikov) to manage risk:
       - High YES inventory: Lower YES bid (buy less) and lower YES ask (sell more).
       - In prediction markets, shorting YES is represented by buying NO shares.
    """
    def __init__(self, market_id: str, venue: str = "polymarket", spread: float = 0.02, inventory_risk: float = 0.0001, quote_size: float = 200.0):
        super().__init__(name="MarketMaker")
        self.market_id = market_id
        self.venue = venue
        self.spread = spread                 # Quoted bid-ask spread
        self.inventory_risk = inventory_risk # Gamma: inventory risk aversion
        self.quote_size = quote_size         # Contract size per quote tick

    def next_tick(self, timestamp: Any, market_state: Dict[str, Any], backtester: BinaryContractBacktester):
        market_venues = market_state.get("markets", {}).get(self.market_id, {})
        if self.venue not in market_venues:
            return

        prices = market_venues[self.venue]
        p_mid = prices.get("YES")
        if p_mid is None:
            return

        # 1. Calculate Inventory (YES positions - NO positions)
        pos_yes = backtester.get_position(self.market_id, "YES")["quantity"]
        pos_no = backtester.get_position(self.market_id, "NO")["quantity"]
        
        # Net inventory of YES contracts (holding NO is a short YES position)
        inventory = pos_yes - pos_no

        # 2. Calculate Skewed Bid and Ask Prices for YES
        # If inventory is positive (too many YES), we lower bid and ask to discourage YES buying and encourage YES selling
        skew = self.inventory_risk * inventory
        
        p_bid = p_mid - (self.spread / 2.0) - skew
        p_ask = p_mid + (self.spread / 2.0) - skew

        # Bound prices strictly between $0.01 and $0.99
        p_bid = max(min(p_bid, 0.98), 0.02)
        p_ask = max(min(p_ask, 0.98), 0.02)
        if p_bid >= p_ask:
            p_bid = p_ask - 0.01

        # 3. Simulate Quote Fills based on market noise on this tick
        # We assume the price fluctuates around p_mid during the tick with some volatility.
        # If the high price exceeds our ask, we get filled on our ask.
        # If the low price falls below our bid, we get filled on our bid.
        volatility = market_state.get("signals", {}).get("tick_volatility", 0.01)
        
        # Draw high and low noise prices for this tick
        noise_high = p_mid + abs(np.random.normal(0, volatility))
        noise_low = p_mid - abs(np.random.normal(0, volatility))

        fill_qty = self.quote_size

        # --- SIMULATE BID FILL ---
        # Noise dropped below our YES bid -> Retail sold to us -> We buy YES (or close NO short)
        if noise_low <= p_bid:
            # We buy YES
            if pos_no > 0:
                # If we hold NO shares (short YES), we buy YES to close the short (which means selling NO in the backtester)
                # Since NO price is 1.00 - YES price, we sell NO at (1.00 - p_bid)
                backtester.sell(timestamp, self.market_id, "NO", 1.00 - p_bid, fill_qty)
            else:
                # Otherwise, buy YES
                backtester.buy(timestamp, self.market_id, "YES", p_bid, fill_qty)

        # --- SIMULATE ASK FILL ---
        # Noise rose above our YES ask -> Retail bought from us -> We sell YES (or open NO short)
        if noise_high >= p_ask:
            # We sell YES
            if pos_yes > 0:
                # If we hold YES shares, we sell them at p_ask
                backtester.sell(timestamp, self.market_id, "YES", p_ask, fill_qty)
            else:
                # Otherwise, we go short YES by buying NO shares at (1.00 - p_ask)
                backtester.buy(timestamp, self.market_id, "NO", 1.00 - p_ask, fill_qty)
