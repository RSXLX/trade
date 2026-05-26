import numpy as np
import pandas as pd
from typing import Dict, List, Any

class ScenarioGenerator:
    """
    Generates realistic, high-fidelity synthetic scenarios for prediction markets.
    These simulations test our consensus-trading, arbitrage, and market-making strategies.
    """
    @staticmethod
    def generate_election_scenario(steps: int = 90) -> List[Dict[str, Any]]:
        """
        Simulates a 90-day political election campaign.
        - True probability undergoes a random walk representing candidate fortunes.
        - Polling averages are generated with noise around the true probability.
        - Market price tracks the true probability with sentiment noise and occasional lags.
        """
        np.random.seed(42) # Deterministic for research reproducibility
        
        # Start at a toss-up (50%)
        true_prob = 0.5
        true_path = []
        for _ in range(steps):
            # Daily drift/volatility
            change = np.random.normal(0, 0.02)
            true_prob = max(min(true_prob + change, 0.98), 0.02)
            true_path.append(true_prob)

        # Decide final resolution outcome based on the final probability at the last step
        winning_outcome = "YES" if true_path[-1] > 0.50 else "NO"

        data = []
        for t in range(steps):
            p_true = true_path[t]
            
            # Polling average is a noisy estimate of true probability (standard error of polls)
            polling_prob = max(min(p_true + np.random.normal(0, 0.03), 0.99), 0.01)

            # Polymarket price tracks true probability but with retail sentiment noise
            sentiment_noise = np.random.normal(0, 0.015)
            q_yes = max(min(p_true + sentiment_noise, 0.98), 0.02)
            q_no = 1.0 - q_yes

            data.append({
                "tick": t,
                "timestamp": f"Day {t+1}",
                "markets": {
                    "election_2026": {
                        "polymarket": {"YES": q_yes, "NO": q_no}
                    }
                },
                "signals": {
                    "true_probability": polling_prob, # Our strategy treats the poll as the "true" model probability
                    "tick_volatility": 0.005
                },
                "winning_outcome": winning_outcome
            })
        return data

    @staticmethod
    def generate_sports_scenario(steps: int = 180) -> List[Dict[str, Any]]:
        """
        Simulates a high-frequency 180-minute football/basketball sports match.
        - Rapid price adjustments, high volume, and massive noise.
        - Great for testing the Market Maker's inventory management and spread capture.
        """
        np.random.seed(99)
        
        true_prob = 0.5
        true_path = []
        
        # Simulating score drift: Team A starts at 50%
        # A random walk with drift simulating play-by-play scoring events
        drift = 0.0
        for t in range(steps):
            if t == 60:  # Team A scores!
                drift = 0.15
            elif t == 120: # Team B scores!
                drift = -0.20
            
            # High volatility in sports
            change = np.random.normal(drift, 0.04)
            true_prob = max(min(true_prob + change, 0.99), 0.01)
            true_path.append(true_prob)
            
            # Decay drift slowly back to normal play
            drift *= 0.92

        winning_outcome = "YES" if true_path[-1] > 0.50 else "NO"

        data = []
        for t in range(steps):
            p_mid = true_path[t]
            
            # Market price fluctuates rapidly with noise
            noise = np.random.normal(0, 0.01)
            q_yes = max(min(p_mid + noise, 0.98), 0.02)
            q_no = 1.0 - q_yes

            data.append({
                "tick": t,
                "timestamp": f"Minute {t+1}",
                "markets": {
                    "sports_match": {
                        "polymarket": {"YES": q_yes, "NO": q_no}
                    }
                },
                "signals": {
                    "tick_volatility": 0.015  # High volatility for the market maker
                },
                "winning_outcome": winning_outcome
            })
        return data

    @staticmethod
    def generate_macro_arb_scenario(steps: int = 100) -> List[Dict[str, Any]]:
        """
        Simulates a macroeconomic announcement (Fed Interest Rate Decision).
        - At tick 50, a surprise rate hike is announced, shifting the probability of 'Rate Above 4.5%' from 30% to 90%.
        - Venue A (Polymarket - highly liquid, active API bots) adjusts instantly (0-tick delay).
        - Venue B (Kalshi - slower/thinner order book) adjusts with a 8-tick delay.
        - Creates a large arbitrage window for the CrossMarketArb strategy.
        """
        np.random.seed(88)
        
        # Start with a low probability (30%)
        prob_path = [0.3] * steps
        
        # Shock event at tick 50
        for t in range(50, steps):
            prob_path[t] = 0.88 + np.random.normal(0, 0.01)

        winning_outcome = "YES" # Settle YES since shock pushes probability to ~88%

        data = []
        for t in range(steps):
            p_base = prob_path[t]
            
            # Venue A (Polymarket) reacts immediately with minimal noise
            q_yes_a = max(min(p_base + np.random.normal(0, 0.005), 0.99), 0.01)
            q_no_a = 1.0 - q_yes_a

            # Venue B (Kalshi) reacts with delay
            if t < 50:
                q_yes_b = max(min(p_base + np.random.normal(0, 0.005), 0.99), 0.01)
            elif t < 58:  # 8-tick reaction delay
                # Gradually adjusts up to the new reality
                adjustment_factor = (t - 49) / 8.0
                delayed_prob = 0.3 + (0.88 - 0.3) * adjustment_factor
                q_yes_b = max(min(delayed_prob + np.random.normal(0, 0.01), 0.99), 0.01)
            else:
                q_yes_b = max(min(p_base + np.random.normal(0, 0.01), 0.99), 0.01)
            
            q_no_b = 1.0 - q_yes_b

            data.append({
                "tick": t,
                "timestamp": f"Second {t+1}",
                "markets": {
                    "macro_event": {
                        "polymarket": {"YES": q_yes_a, "NO": q_no_a},
                        "kalshi": {"YES": q_yes_b, "NO": q_no_b}
                    }
                },
                "signals": {
                    "tick_volatility": 0.002
                },
                "winning_outcome": winning_outcome
            })
        return data
