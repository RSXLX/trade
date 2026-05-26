from abc import ABC, abstractmethod
from typing import Dict, Any
from prediction_market_sandbox.core.backtester import BinaryContractBacktester

class PredictionMarketStrategyBase(ABC):
    """
    Abstract base class for all prediction market strategies.
    Strategies process state updates and route buy/sell actions to the backtester.
    """
    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def next_tick(self, timestamp: Any, market_state: Dict[str, Any], backtester: BinaryContractBacktester):
        """
        Called on every tick/time step of the simulation.
        
        Parameters:
        - timestamp: The current simulation timestamp/index.
        - market_state: Dict containing the current state of the markets and signals.
            Structure:
            {
                "markets": {
                    "market_id": {
                        "venue_1": {"YES": price, "NO": price, ...},
                        "venue_2": {"YES": price, "NO": price, ...}
                    }
                },
                "signals": {
                    "signal_name": value
                }
            }
        - backtester: BinaryContractBacktester instance to query positions/cash and execute trades.
        """
        pass
