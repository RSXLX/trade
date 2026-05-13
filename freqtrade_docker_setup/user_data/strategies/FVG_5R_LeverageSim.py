# pragma pylint: disable=missing-docstring, invalid-name, pointless-string-statement
# flake8: noqa: F401

from datetime import datetime
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, DecimalParameter, IntParameter, informative
from pandas import DataFrame
import talib.abstract as ta


class FVG_5R_LeverageSim(IStrategy):
    """
    Simulated futures FVG strategy: 100x leverage + structure-stop + 5R target.

    IMPORTANT:
    - This is designed for dry-run/backtesting first.
    - 100x leverage is extremely risky. A small adverse price move can liquidate the position.
    - Structure stop is approximated from the active FVG / recent swing low.

    Logic:
    - 1h bullish trend filter.
    - 5m bullish FVG + BOS + liquidity sweep confirmation.
    - Entry on FVG retest/rejection.
    - Store structural stop estimate in indicators.
    - custom_exit closes when price reaches 5R from estimated structural stop.
    """

    INTERFACE_VERSION = 3

    timeframe = "5m"
    can_short = False
    startup_candle_count = 240

    # ROI is intentionally high; custom 5R exit is the main target logic.
    minimal_roi = {"0": 0.50}

    # Hard emergency stop. With 100x leverage this is still very large account risk.
    stoploss = -0.020

    trailing_stop = False
    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    leverage_value = 100.0
    reward_r = DecimalParameter(3.0, 8.0, default=5.0, decimals=1, space="sell", optimize=True)
    swing_window = IntParameter(5, 20, default=10, space="buy", optimize=True)
    sweep_lookback = IntParameter(3, 18, default=8, space="buy", optimize=True)
    fvg_lookback = IntParameter(3, 24, default=12, space="buy", optimize=True)
    min_gap_atr = DecimalParameter(0.12, 0.80, default=0.30, decimals=2, space="buy", optimize=True)
    min_volume_mult = DecimalParameter(1.0, 2.5, default=1.2, decimals=1, space="buy", optimize=True)
    stop_buffer_atr = DecimalParameter(0.05, 0.50, default=0.15, decimals=2, space="sell", optimize=True)

    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["trend_ok"] = (
            (dataframe["close"] > dataframe["ema_50"]) &
            (dataframe["ema_50"] > dataframe["ema_200"]) &
            (dataframe["rsi"] > 50) &
            (dataframe["adx"] > 15)
        ).astype("int")
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()

        local_low = dataframe["low"].shift(1).rolling(self.swing_window.value).min()
        local_high = dataframe["high"].shift(1).rolling(self.swing_window.value).max()
        dataframe["local_low"] = local_low

        dataframe["liquidity_sweep"] = (
            (dataframe["low"] < local_low) &
            (dataframe["close"] > local_low) &
            (dataframe["volume"] > dataframe["volume_mean_20"])
        ).astype("int")
        dataframe["recent_sweep"] = dataframe["liquidity_sweep"].rolling(self.sweep_lookback.value).max().fillna(0)

        dataframe["bos_up"] = (
            (dataframe["close"] > local_high) &
            (dataframe["close"] > dataframe["open"])
        ).astype("int")
        dataframe["recent_bos"] = dataframe["bos_up"].rolling(self.sweep_lookback.value).max().fillna(0)

        dataframe["bull_fvg"] = (dataframe["low"] > dataframe["high"].shift(2)).astype("int")
        dataframe["fvg_low"] = dataframe["high"].shift(2)
        dataframe["fvg_high"] = dataframe["low"]
        dataframe["fvg_size"] = dataframe["fvg_high"] - dataframe["fvg_low"]
        dataframe["valid_bull_fvg"] = (
            (dataframe["bull_fvg"] == 1) &
            (dataframe["fvg_size"] > dataframe["atr"] * self.min_gap_atr.value) &
            (dataframe["volume"] > dataframe["volume_mean_20"] * self.min_volume_mult.value)
        ).astype("int")

        dataframe["active_fvg_low"] = dataframe["fvg_low"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_fvg_high"] = dataframe["fvg_high"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_fvg_mid"] = (dataframe["active_fvg_low"] + dataframe["active_fvg_high"]) / 2

        dataframe["structure_stop"] = (
            dataframe[["active_fvg_low", "local_low"]].min(axis=1) - (dataframe["atr"] * self.stop_buffer_atr.value)
        )
        dataframe["risk_distance"] = dataframe["close"] - dataframe["structure_stop"]
        dataframe["target_5r"] = dataframe["close"] + (dataframe["risk_distance"] * self.reward_r.value)

        dataframe["fvg_reject"] = (
            (dataframe["low"] <= dataframe["active_fvg_high"]) &
            (dataframe["close"] >= dataframe["active_fvg_low"]) &
            (dataframe["close"] > dataframe["active_fvg_mid"]) &
            (dataframe["close"] > dataframe["open"])
        ).astype("int")
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (dataframe["trend_ok_1h"] == 1) &
                (dataframe["ema_21"] > dataframe["ema_55"]) &
                (dataframe["recent_sweep"] > 0) &
                (dataframe["recent_bos"] > 0) &
                (dataframe["fvg_reject"] == 1) &
                (dataframe["risk_distance"] > 0) &
                (dataframe["risk_distance"] < dataframe["close"] * 0.012) &
                (dataframe["volume"] > 0)
            ),
            "enter_long"
        ] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (
                    (dataframe["close"] < dataframe["structure_stop"]) |
                    (dataframe["trend_ok_1h"] == 0) |
                    (dataframe["close"] < dataframe["ema_55"])
                ) &
                (dataframe["volume"] > 0)
            ),
            "exit_long"
        ] = 1
        return dataframe

    def leverage(self, pair: str, current_time: datetime, current_rate: float,
                 proposed_leverage: float, max_leverage: float, entry_tag: str | None,
                 side: str, **kwargs) -> float:
        return min(self.leverage_value, max_leverage)

    def custom_exit(self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
                    current_profit: float, **kwargs):
        dataframe, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if dataframe is None or dataframe.empty:
            return None

        last = dataframe.iloc[-1]
        structure_stop = float(last.get("structure_stop", 0) or 0)
        if structure_stop <= 0 or trade.open_rate <= structure_stop:
            return None

        risk = trade.open_rate - structure_stop
        target = trade.open_rate + (risk * float(self.reward_r.value))

        if current_rate >= target:
            return "take_profit_5r"

        if current_rate <= structure_stop:
            return "structure_stop"

        return None
