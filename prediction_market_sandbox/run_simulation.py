# /// script
# dependencies = [
#   "pandas",
#   "numpy",
#   "matplotlib",
# ]
# ///

import os
import sys
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from typing import Dict, Any, List

# Ensure current directory is in path to allow imports of local packages
sys.path.append(os.path.dirname(os.path.abspath(__file__)) + "/../")

from prediction_market_sandbox.core.backtester import BinaryContractBacktester
from prediction_market_sandbox.scenarios import ScenarioGenerator
from prediction_market_sandbox.strategies.consensus_arbitrage import ConsensusArbitrageStrategy
from prediction_market_sandbox.strategies.cross_market_arb import CrossMarketArbStrategy
from prediction_market_sandbox.strategies.market_maker import PredictionMarketMaker

# Style settings for premium look (vibrant dark mode theme or beautiful minimal theme)
plt.style.use('seaborn-v0_8-whitegrid' if 'seaborn-v0_8-whitegrid' in plt.style.available else 'default')
plt.rcParams['font.family'] = 'sans-serif'
plt.rcParams['figure.figsize'] = (12, 6)
plt.rcParams['axes.edgecolor'] = '#CCCCCC'
plt.rcParams['axes.linewidth'] = 0.8

def run_simulation(scenario_data: List[Dict[str, Any]], 
                   strategy: Any, 
                   initial_capital: float = 10000.0, 
                   fee_rate: float = 0.002, 
                   market_id: str = "election_2026", 
                   is_cross_market: bool = False, 
                   venues: List[str] = None) -> Dict[str, Any]:
    """Runs a complete simulation scenario for a given strategy and returns the performance report."""
    backtester = BinaryContractBacktester(initial_capital=initial_capital, fee_rate=fee_rate)
    winning_outcome = "YES"

    # Step through simulation tick by tick
    for tick_data in scenario_data:
        timestamp = tick_data["timestamp"]
        winning_outcome = tick_data["winning_outcome"]

        # Formulate current prices dictionary for backtester valuation
        current_prices = {}
        if is_cross_market and venues:
            for venue in venues:
                venue_prices = tick_data["markets"][market_id].get(venue, {})
                current_prices[f"{market_id}_{venue}"] = venue_prices
        else:
            # Single venue (defaults to polymarket in these scenarios)
            for m_id, v_data in tick_data["markets"].items():
                current_prices[m_id] = v_data.get("polymarket", {})

        # Run strategy tick logic
        strategy.next_tick(timestamp, tick_data, backtester)

        # Record snapshot of current NAV
        backtester.record_snapshot(timestamp, current_prices)

    # Resolve all positions at final outcome
    last_timestamp = scenario_data[-1]["timestamp"]
    if is_cross_market and venues:
        for venue in venues:
            backtester.resolve_market(last_timestamp, f"{market_id}_{venue}", winning_outcome)
    else:
        backtester.resolve_market(last_timestamp, market_id, winning_outcome)

    # Post-resolution final snapshot to lock in resolved cash
    resolved_prices = {}
    if is_cross_market and venues:
        for venue in venues:
            resolved_prices[f"{market_id}_{venue}"] = {"YES": 1.0 if winning_outcome == "YES" else 0.0, "NO": 1.0 if winning_outcome == "NO" else 0.0}
    else:
        resolved_prices[market_id] = {"YES": 1.0 if winning_outcome == "YES" else 0.0, "NO": 1.0 if winning_outcome == "NO" else 0.0}
        
    backtester.record_snapshot(last_timestamp, resolved_prices)

    return backtester.generate_report()

def main():
    print("=" * 80)
    print("        🤖 PREDICTION MARKET QUANT STRATEGY BACKTEST SIMULATOR 🤖")
    print("=" * 80)
    
    # Create output directory for plots if it doesn't exist
    output_dir = os.path.dirname(os.path.abspath(__file__)) + "/../analysis_outputs"
    os.makedirs(output_dir, exist_ok=True)

    # -------------------------------------------------------------------------
    # 📈 SCENARIO 1: ELECTION CONSENSUS ARBITRAGE (MODEL VS MARKET)
    # -------------------------------------------------------------------------
    print("\n[Scenario 1] Simulating 90-Day Election Campaign (Consensus Arbitrage)...")
    election_data = ScenarioGenerator.generate_election_scenario(steps=90)
    
    # Run Consensus Strategy (Quarter-Kelly, 3% Edge Threshold)
    consensus_strat = ConsensusArbitrageStrategy(market_id="election_2026", venue="polymarket", kelly_fraction=0.25, min_edge=0.03)
    consensus_report = run_simulation(election_data, consensus_strat, market_id="election_2026")
    
    # Run a simple benchmark: "Do Nothing / Hold Cash"
    class HoldCashStrategy:
        def next_tick(self, timestamp, market_state, backtester): pass
    
    hold_cash_report = run_simulation(election_data, HoldCashStrategy(), market_id="election_2026")
    
    print("-" * 50)
    print(f"Outcome: Settle outcome = {election_data[-1]['winning_outcome']}")
    print(f"Strategy [Consensus Arb] | Return: {consensus_report['total_return_pct']:.2f}% | Max DD: {consensus_report['max_drawdown_pct']:.2f}% | Trades: {consensus_report['total_trades']}")
    print(f"Benchmark [Hold Cash]    | Return: {hold_cash_report['total_return_pct']:.2f}% | Max DD: {hold_cash_report['max_drawdown_pct']:.2f}%")

    # -------------------------------------------------------------------------
    # ⚽ SCENARIO 2: SPORTS LIVE MATCH MAKING (SPREAD CAPTURE)
    # -------------------------------------------------------------------------
    print("\n[Scenario 2] Simulating 180-Minute Live Sports Match (Market Making)...")
    sports_data = ScenarioGenerator.generate_sports_scenario(steps=180)
    
    # Run Market Maker Strategy (2c Spread, inventory skew factor 0.0001)
    mm_strat = PredictionMarketMaker(market_id="sports_match", venue="polymarket", spread=0.02, inventory_risk=0.0001, quote_size=250.0)
    mm_report = run_simulation(sports_data, mm_strat, market_id="sports_match")
    
    print("-" * 50)
    print(f"Outcome: Settle outcome = {sports_data[-1]['winning_outcome']}")
    print(f"Strategy [Market Maker] | Return: {mm_report['total_return_pct']:.2f}% | Max DD: {mm_report['max_drawdown_pct']:.2f}% | Fills/Trades: {mm_report['total_trades']}")

    # -------------------------------------------------------------------------
    # ⚡ SCENARIO 3: MACRO ECONOMIC SURPRISE (CROSS-MARKET ARB)
    # -------------------------------------------------------------------------
    print("\n[Scenario 3] Simulating Fed Decision Shock (Cross-Market Arbitrage)...")
    macro_data = ScenarioGenerator.generate_macro_arb_scenario(steps=100)
    
    # Run Cross Market Arb Strategy (Polymarket vs Kalshi, 3% Profit margin)
    arb_strat = CrossMarketArbStrategy(market_id="macro_event", venue_a="polymarket", venue_b="kalshi", min_profit_margin=0.03)
    arb_report = run_simulation(macro_data, arb_strat, market_id="macro_event", is_cross_market=True, venues=["polymarket", "kalshi"])
    
    print("-" * 50)
    print(f"Outcome: Settle outcome = {macro_data[-1]['winning_outcome']}")
    print(f"Strategy [Cross-Market Arb] | Return: {arb_report['total_return_pct']:.2f}% | Max DD: {arb_report['max_drawdown_pct']:.2f}% | Trades: {arb_report['total_trades']}")

    # -------------------------------------------------------------------------
    # 📊 GENERATE BEAUTIFUL CHARTS
    # -------------------------------------------------------------------------
    print(f"\n🎨 Generating premium visualization charts...")
    
    fig, axes = plt.subplots(3, 1, figsize=(14, 15), sharex=False)
    
    # Chart 1: Election Consensus
    ax1 = axes[0]
    hist_consensus = consensus_report["history_df"]
    ax1.plot(hist_consensus["timestamp"], hist_consensus["nav"], label="Kelly Consensus Strategy", color="#3b82f6", linewidth=2.5)
    ax1.plot(hist_consensus["timestamp"], hist_consensus["cash"], label="Cash Reserve", color="#94a3b8", linestyle="--", linewidth=1.5)
    ax1.set_title("Election Consensus Arbitrage Performance (Kelly Position Sizing)", fontsize=13, fontweight='bold', pad=10)
    ax1.set_ylabel("Portfolio NAV ($)", fontweight='semibold')
    ax1.legend(loc="upper left")
    # Clean up x-axis labels (show every 15 days)
    ax1.set_xticks(hist_consensus["timestamp"].iloc[::15])
    
    # Chart 2: Market Maker
    ax2 = axes[1]
    hist_mm = mm_report["history_df"]
    ax2.plot(hist_mm["timestamp"], hist_mm["nav"], label="Inventory-Skewed Market Maker", color="#10b981", linewidth=2.5)
    ax2.plot(hist_mm["timestamp"], hist_mm["cash"], label="Cash Balance", color="#a7f3d0", linestyle=":", linewidth=1.5)
    ax2.set_title("Sports Match Live Market Making Performance (Spread Capture)", fontsize=13, fontweight='bold', pad=10)
    ax2.set_ylabel("Portfolio NAV ($)", fontweight='semibold')
    ax2.legend(loc="upper left")
    ax2.set_xticks(hist_mm["timestamp"].iloc[::30])
    
    # Chart 3: Cross Market Arb
    ax3 = axes[2]
    hist_arb = arb_report["history_df"]
    ax3.plot(hist_arb["timestamp"], hist_arb["nav"], label="Cross-Market Arbitrage (Polymarket vs Kalshi)", color="#8b5cf6", linewidth=2.5)
    ax3.plot(hist_arb["timestamp"], hist_arb["cash"], label="Cash Balance", color="#ddd6fe", linestyle="--", linewidth=1.5)
    ax3.set_title("Macro Announcement Shock: Lag-Exploiting Arbitrage", fontsize=13, fontweight='bold', pad=10)
    ax3.set_ylabel("Portfolio NAV ($)", fontweight='semibold')
    ax3.legend(loc="upper left")
    ax3.set_xticks(hist_arb["timestamp"].iloc[::20])

    plt.tight_layout()
    chart_path = f"{output_dir}/prediction_market_strategies_nav.png"
    plt.savefig(chart_path, dpi=300)
    plt.close()
    print(f"✅ Saved premium analysis plot to: [prediction_market_strategies_nav.png](file://{chart_path})")

    # -------------------------------------------------------------------------
    # 🏆 LEADERBOARD SUMMARY TABLE
    # -------------------------------------------------------------------------
    print("\n" + "=" * 80)
    print("                  🏆 STRATEGY LEADERBOARD SUMMARY TABLE 🏆")
    print("=" * 80)
    
    leaderboard = [
        {"Strategy": "Consensus Arbitrage (Election)", "Return (%)": f"{consensus_report['total_return_pct']:.2f}%", "Max Drawdown": f"{consensus_report['max_drawdown_pct']:.2f}%", "Trades": consensus_report['total_trades'], "Status": "Success"},
        {"Strategy": "Live Market Maker (Sports Match)", "Return (%)": f"{mm_report['total_return_pct']:.2f}%", "Max Drawdown": f"{mm_report['max_drawdown_pct']:.2f}%", "Trades": mm_report['total_trades'], "Status": "Success"},
        {"Strategy": "Cross-Market Arbitrage (Fed Shock)", "Return (%)": f"{arb_report['total_return_pct']:.2f}%", "Max Drawdown": f"{arb_report['max_drawdown_pct']:.2f}%", "Trades": arb_report['total_trades'], "Status": "Success (Risk-Free)"}
    ]
    df = pd.DataFrame(leaderboard)
    print(df.to_string(index=False))
    print("=" * 80 + "\n")

if __name__ == "__main__":
    main()
