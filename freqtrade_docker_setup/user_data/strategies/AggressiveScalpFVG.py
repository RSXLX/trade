# pragma pylint: disable=missing-docstring, invalid-name, pointless-string-statement
# flake8: noqa: F401

from freqtrade.strategy import IStrategy, IntParameter, DecimalParameter, informative
from pandas import DataFrame
import talib.abstract as ta
import freqtrade.vendor.qtpylib.indicators as qtpylib


class AggressiveScalpFVG(IStrategy):
    """
    Aggressive 5m scalping strategy with multi-timeframe FVG / price action filter.

    This is a stricter version of AggressiveScalpPullback:
    - 1h confirms broader bullish structure.
    - 5m trend must remain bullish.
    - Entry requires a pullback/rejection inside a recent bullish FVG zone.
    """

    INTERFACE_VERSION = 3

    timeframe = "5m"
    startup_candle_count = 240
    can_short = False

    minimal_roi = {
        "0": 0.020,
        "12": 0.012,
        "30": 0.006,
        "60": 0
    }

    stoploss = -0.038

    trailing_stop = True
    trailing_stop_positive = 0.007
    trailing_stop_positive_offset = 0.016
    trailing_only_offset_is_reached = True

    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    buy_rsi = IntParameter(28, 48, default=40, space="buy", optimize=True)
    buy_adx = IntParameter(14, 35, default=18, space="buy", optimize=True)
    min_gap_atr = DecimalParameter(0.10, 0.70, default=0.25, decimals=2, space="buy", optimize=True)
    fvg_lookback = IntParameter(3, 18, default=9, space="buy", optimize=True)
    retest_depth = DecimalParameter(0.15, 0.85, default=0.50, decimals=2, space="buy", optimize=True)

    sell_rsi = IntParameter(62, 82, default=72, space="sell", optimize=True)

    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["structure_bullish"] = (
            (dataframe["close"] > dataframe["ema_50"]) &
            (dataframe["ema_50"] > dataframe["ema_200"]) &
            (dataframe["rsi"] > 50) &
            (dataframe["adx"] > 15)
        ).astype("int")
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_8"] = ta.EMA(dataframe, timeperiod=8)
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()

        bollinger = qtpylib.bollinger_bands(qtpylib.typical_price(dataframe), window=20, stds=2)
        dataframe["bb_lowerband"] = bollinger["lower"]
        dataframe["bb_middleband"] = bollinger["mid"]
        dataframe["bb_upperband"] = bollinger["upper"]
        dataframe["bb_percent"] = (
            (dataframe["close"] - dataframe["bb_lowerband"]) /
            (dataframe["bb_upperband"] - dataframe["bb_lowerband"])
        )

        dataframe["bull_fvg"] = (dataframe["low"] > dataframe["high"].shift(2)).astype("int")
        dataframe["fvg_low"] = dataframe["high"].shift(2)
        dataframe["fvg_high"] = dataframe["low"]
        dataframe["fvg_size"] = dataframe["fvg_high"] - dataframe["fvg_low"]
        dataframe["valid_bull_fvg"] = (
            (dataframe["bull_fvg"] == 1) &
            (dataframe["fvg_size"] > dataframe["atr"] * self.min_gap_atr.value) &
            (dataframe["volume"] > dataframe["volume_mean_20"])
        ).astype("int")

        dataframe["active_fvg_low"] = dataframe["fvg_low"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_fvg_high"] = dataframe["fvg_high"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_fvg_mid"] = dataframe["active_fvg_low"] + ((dataframe["active_fvg_high"] - dataframe["active_fvg_low"]) * self.retest_depth.value)
        dataframe["fvg_rejection"] = (
            (dataframe["low"] <= dataframe["active_fvg_high"]) &
            (dataframe["close"] >= dataframe["active_fvg_low"]) &
            (dataframe["close"] <= dataframe["active_fvg_high"]) &
            (dataframe["close"] > dataframe["active_fvg_mid"]) &
            (dataframe["close"] > dataframe["open"])
        ).astype("int")

        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (dataframe["structure_bullish_1h"] == 1) &
                (dataframe["ema_8"] > dataframe["ema_21"]) &
                (dataframe["ema_21"] > dataframe["ema_55"]) &
                (dataframe["close"] > dataframe["ema_55"]) &
                (dataframe["rsi"] < self.buy_rsi.value) &
                (dataframe["bb_percent"] < 0.45) &
                (dataframe["adx"] > self.buy_adx.value) &
                (dataframe["fvg_rejection"] == 1) &
                (dataframe["volume"] > 0)
            ),
            "enter_long"
        ] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (
                    (dataframe["rsi"] > self.sell_rsi.value) |
                    qtpylib.crossed_below(dataframe["ema_8"], dataframe["ema_21"]) |
                    (dataframe["close"] > dataframe["bb_upperband"]) |
                    (dataframe["structure_bullish_1h"] == 0)
                ) &
                (dataframe["volume"] > 0)
            ),
            "exit_long"
        ] = 1
        return dataframe

    def custom_stoploss(self, pair: str, trade, current_time, current_rate: float,
                        current_profit: float, **kwargs) -> float:
        if current_profit > 0.025:
            return -0.007
        if current_profit > 0.015:
            return -0.012
        if current_profit > 0.008:
            return -0.018
        return self.stoploss
