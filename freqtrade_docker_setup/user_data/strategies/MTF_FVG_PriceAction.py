# pragma pylint: disable=missing-docstring, invalid-name, pointless-string-statement
# flake8: noqa: F401

from freqtrade.strategy import IStrategy, IntParameter, DecimalParameter, informative
from pandas import DataFrame
import talib.abstract as ta


class MTF_FVG_PriceAction(IStrategy):
    """
    Multi-timeframe Fair Value Gap / Price Action strategy for Freqtrade.

    Idea:
    - 1h timeframe defines higher-timeframe trend and structure.
    - 5m timeframe detects bullish FVG and waits for a mitigation/retest.
    - Long-only spot strategy for crypto.

    Bullish FVG definition used here:
    - Candle N low is above candle N-2 high, leaving an imbalance gap.
    - Gap zone: [high(N-2), low(N)].
    - Entry happens when price pulls back into the most recent bullish FVG while HTF trend remains bullish.
    """

    INTERFACE_VERSION = 3

    timeframe = "5m"
    can_short = False
    startup_candle_count = 240

    minimal_roi = {
        "0": 0.035,
        "30": 0.020,
        "90": 0.010,
        "180": 0
    }

    stoploss = -0.045

    trailing_stop = True
    trailing_stop_positive = 0.012
    trailing_stop_positive_offset = 0.026
    trailing_only_offset_is_reached = True

    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    fvg_lookback = IntParameter(3, 24, default=12, space="buy", optimize=True)
    min_gap_atr = DecimalParameter(0.15, 0.90, default=0.35, decimals=2, space="buy", optimize=True)
    retest_depth = DecimalParameter(0.15, 0.85, default=0.55, decimals=2, space="buy", optimize=True)
    max_rsi = IntParameter(48, 68, default=60, space="buy", optimize=True)

    exit_rsi = IntParameter(65, 82, default=74, space="sell", optimize=True)

    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["swing_high"] = dataframe["high"].rolling(5).max()
        dataframe["swing_low"] = dataframe["low"].rolling(5).min()
        dataframe["structure_bullish"] = (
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

        # Bullish FVG on 5m: current low > high from two candles ago.
        dataframe["bull_fvg"] = (dataframe["low"] > dataframe["high"].shift(2)).astype("int")
        dataframe["fvg_low"] = dataframe["high"].shift(2)
        dataframe["fvg_high"] = dataframe["low"]
        dataframe["fvg_size"] = dataframe["fvg_high"] - dataframe["fvg_low"]
        dataframe["valid_bull_fvg"] = (
            (dataframe["bull_fvg"] == 1) &
            (dataframe["fvg_size"] > dataframe["atr"] * self.min_gap_atr.value) &
            (dataframe["volume"] > dataframe["volume_mean_20"])
        ).astype("int")

        # Keep the most recent valid bullish FVG zone.
        dataframe["active_fvg_low"] = dataframe["fvg_low"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_fvg_high"] = dataframe["fvg_high"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_fvg_mid"] = dataframe["active_fvg_low"] + ((dataframe["active_fvg_high"] - dataframe["active_fvg_low"]) * self.retest_depth.value)

        dataframe["touches_fvg"] = (
            (dataframe["low"] <= dataframe["active_fvg_high"]) &
            (dataframe["close"] >= dataframe["active_fvg_low"]) &
            (dataframe["close"] <= dataframe["active_fvg_high"])
        ).astype("int")

        dataframe["rejects_fvg"] = (
            (dataframe["touches_fvg"] == 1) &
            (dataframe["close"] > dataframe["active_fvg_mid"]) &
            (dataframe["close"] > dataframe["open"])
        ).astype("int")

        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (dataframe["structure_bullish_1h"] == 1) &
                (dataframe["ema_21"] > dataframe["ema_55"]) &
                (dataframe["rejects_fvg"] == 1) &
                (dataframe["rsi"] < self.max_rsi.value) &
                (dataframe["volume"] > 0)
            ),
            "enter_long"
        ] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (
                    (dataframe["rsi"] > self.exit_rsi.value) |
                    (dataframe["close"] < dataframe["ema_55"]) |
                    (dataframe["structure_bullish_1h"] == 0)
                ) &
                (dataframe["volume"] > 0)
            ),
            "exit_long"
        ] = 1
        return dataframe

    def custom_stoploss(self, pair: str, trade, current_time, current_rate: float,
                        current_profit: float, **kwargs) -> float:
        if current_profit > 0.040:
            return -0.012
        if current_profit > 0.025:
            return -0.018
        if current_profit > 0.012:
            return -0.026
        return self.stoploss
