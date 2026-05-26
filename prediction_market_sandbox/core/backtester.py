import pandas as pd
import numpy as np
from typing import Dict, Any, List

class BinaryContractBacktester:
    """
    A specialized backtester for binary contract (Prediction Market) trading.
    Tracks portfolio balances, contract positions, average cost, transaction fees, 
    and handles final resolution settlement ($1.00 or $0.00).
    """
    def __init__(self, initial_capital: float = 10000.0, fee_rate: float = 0.002):
        self.initial_capital = initial_capital
        self.fee_rate = fee_rate # default 0.2% fee (e.g., Kalshi/Polymarket fee models)
        
        # Portfolio State
        self.cash = initial_capital
        
        # Positions: {market_id: {outcome: {"quantity": float, "avg_price": float}}}
        # e.g., {"election_24": {"YES": {"quantity": 1000.0, "avg_price": 0.52}}}
        self.positions: Dict[str, Dict[str, Dict[str, float]]] = {}
        
        # Trade Log
        self.trades: List[Dict[str, Any]] = []
        
        # Equity Curve History: List of dicts representing portfolio NAV over time
        self.history: List[Dict[str, Any]] = []

    def get_position(self, market_id: str, outcome: str) -> Dict[str, float]:
        """Returns the quantity and average price of a position."""
        if market_id in self.positions and outcome in self.positions[market_id]:
            return self.positions[market_id][outcome]
        return {"quantity": 0.0, "avg_price": 0.0}

    def get_portfolio_value(self, current_prices: Dict[str, Dict[str, float]]) -> float:
        """
        Calculates Net Asset Value (NAV) = cash + sum(quantity * current_price).
        If current_prices is missing a price, it falls back to the average entry price (book value).
        """
        nav = self.cash
        for market_id, outcomes in self.positions.items():
            for outcome, pos in outcomes.items():
                qty = pos["quantity"]
                if qty > 0:
                    # Try to get current market price
                    price = current_prices.get(market_id, {}).get(outcome, pos["avg_price"])
                    nav += qty * price
        return nav

    def buy(self, timestamp: Any, market_id: str, outcome: str, price: float, quantity: float) -> bool:
        """
        Executes a buy order. Bounded between $0.01 and $0.99.
        Deducts cash = quantity * price + fees.
        """
        if quantity <= 0 or price <= 0 or price >= 1.0:
            return False

        cost = quantity * price
        fee = cost * self.fee_rate
        total_cost = cost + fee

        if self.cash < total_cost:
            # Capital constraint: adjust quantity down to what we can afford
            max_afford_cost = self.cash / (1.0 + self.fee_rate)
            quantity = max_afford_cost / price
            cost = quantity * price
            fee = cost * self.fee_rate
            total_cost = cost + fee
            if quantity < 1.0:  # Don't trade trivial fractions
                return False

        # Deduct cash
        self.cash -= total_cost

        # Update position
        if market_id not in self.positions:
            self.positions[market_id] = {}
        if outcome not in self.positions[market_id]:
            self.positions[market_id][outcome] = {"quantity": 0.0, "avg_price": 0.0}

        pos = self.positions[market_id][outcome]
        old_qty = pos["quantity"]
        old_avg = pos["avg_price"]

        new_qty = old_qty + quantity
        new_avg = ((old_qty * old_avg) + (quantity * price)) / new_qty if new_qty > 0 else 0.0

        self.positions[market_id][outcome] = {"quantity": new_qty, "avg_price": new_avg}

        # Log trade
        self.trades.append({
            "timestamp": timestamp,
            "market_id": market_id,
            "outcome": outcome,
            "type": "BUY",
            "price": price,
            "quantity": quantity,
            "fee": fee,
            "cash_after": self.cash
        })
        return True

    def sell(self, timestamp: Any, market_id: str, outcome: str, price: float, quantity: float) -> bool:
        """
        Executes a sell order (liquidation of existing shares).
        Adds cash = quantity * price - fees.
        """
        pos = self.get_position(market_id, outcome)
        held_qty = pos["quantity"]

        if quantity <= 0 or held_qty <= 0 or price <= 0:
            return False

        # Can't sell more than we hold
        quantity = min(quantity, held_qty)

        revenue = quantity * price
        fee = revenue * self.fee_rate
        net_revenue = revenue - fee

        # Update cash and position
        self.cash += net_revenue
        new_qty = held_qty - quantity
        
        if new_qty == 0:
            del self.positions[market_id][outcome]
            if not self.positions[market_id]:
                del self.positions[market_id]
        else:
            self.positions[market_id][outcome]["quantity"] = new_qty

        # Log trade
        self.trades.append({
            "timestamp": timestamp,
            "market_id": market_id,
            "outcome": outcome,
            "type": "SELL",
            "price": price,
            "quantity": quantity,
            "fee": fee,
            "cash_after": self.cash,
            "realized_pnl": quantity * (price - pos["avg_price"]) - fee
        })
        return True

    def record_snapshot(self, timestamp: Any, current_prices: Dict[str, Dict[str, float]]):
        """Records a snapshot of portfolio value and positions for charting."""
        nav = self.get_portfolio_value(current_prices)
        self.history.append({
            "timestamp": timestamp,
            "cash": self.cash,
            "nav": nav,
            "num_positions": sum(len(outcomes) for outcomes in self.positions.values())
        })

    def resolve_market(self, timestamp: Any, market_id: str, winning_outcome: str):
        """
        Resolves a market.
        - Shares matching winning_outcome are converted to cash at $1.00 per share (no fees).
        - All other shares in this market resolve to $0.00.
        """
        if market_id not in self.positions:
            return

        outcomes = list(self.positions[market_id].keys())
        for outcome in outcomes:
            pos = self.positions[market_id][outcome]
            qty = pos["quantity"]
            avg_price = pos["avg_price"]

            if qty <= 0:
                continue

            payout_per_share = 1.0 if outcome == winning_outcome else 0.0
            payout_total = qty * payout_per_share
            self.cash += payout_total

            # Log resolution
            self.trades.append({
                "timestamp": timestamp,
                "market_id": market_id,
                "outcome": outcome,
                "type": "RESOLUTION",
                "price": payout_per_share,
                "quantity": qty,
                "fee": 0.0,
                "cash_after": self.cash,
                "realized_pnl": payout_total - (qty * avg_price)
            })

        # Remove market from positions
        del self.positions[market_id]

    def generate_report(self) -> Dict[str, Any]:
        """Generates a summary of performance metrics."""
        history_df = pd.DataFrame(self.history)
        if history_df.empty:
            return {"status": "No history recorded"}

        final_nav = history_df["nav"].iloc[-1]
        total_pnl = final_nav - self.initial_capital
        total_return = (final_nav - self.initial_capital) / self.initial_capital * 100

        # Drawdown calculation
        history_df["peak"] = history_df["nav"].cummax()
        history_df["dd"] = (history_df["nav"] - history_df["peak"]) / history_df["peak"] * 100
        max_dd = history_df["dd"].min()

        # Trades analysis
        trades_df = pd.DataFrame(self.trades)
        if trades_df.empty or "type" not in trades_df.columns:
            regular_trades = pd.DataFrame(columns=["type"])
            resolutions = pd.DataFrame(columns=["type"])
            win_rate = 0.0
            total_fees = 0.0
        else:
            # Exclude RESOLUTION entries for trade count but include them for PnL
            regular_trades = trades_df[trades_df["type"].isin(["BUY", "SELL"])]
            resolutions = trades_df[trades_df["type"] == "RESOLUTION"]

            realized_pnls = trades_df["realized_pnl"].dropna()
            win_rate = (realized_pnls > 0).mean() * 100 if len(realized_pnls) > 0 else 0.0
            total_fees = trades_df["fee"].sum()

        return {
            "initial_capital": self.initial_capital,
            "final_nav": final_nav,
            "total_return_pct": total_return,
            "max_drawdown_pct": max_dd,
            "total_trades": len(regular_trades),
            "total_resolutions": len(resolutions),
            "win_rate_pct": win_rate,
            "total_pnl": total_pnl,
            "total_fees_paid": total_fees,
            "history_df": history_df,
            "trades_df": trades_df
        }
