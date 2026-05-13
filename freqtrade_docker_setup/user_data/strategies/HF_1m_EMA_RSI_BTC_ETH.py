# pragma pylint: disable=missing-docstring, invalid-name
# flake8: noqa: F401

from datetime import datetime
from freqtrade.strategy import IStrategy
from pandas import DataFrame
import talib.abstract as ta
import freqtrade.vendor.qtpylib.indicators as qtpylib


class HF_1m_EMA_RSI_BTC_ETH(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "1m"
    can_short = True
    startup_candle_count = 120

    minimal_roi = {"0": 0.018, "6": 0.010, "15": 0.004, "30": 0}
    stoploss = -0.020

    trailing_stop = True
    trailing_stop_positive = 0.004
    trailing_stop_positive_offset = 0.010
    trailing_only_offset_is_reached = True

    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    leverage_value = 20.0

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_9"] = ta.EMA(dataframe, timeperiod=9)
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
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
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        if metadata.get("pair") not in {"BTC/USDT:USDT", "ETH/USDT:USDT"}:
            return dataframe

        dataframe.loc[
            (
                (dataframe["ema_9"] > dataframe["ema_21"]) &
                (dataframe["close"] > dataframe["ema_50"]) &
                (dataframe["rsi"] > 45) &
                (dataframe["rsi"] < 68) &
                (dataframe["bb_percent"] < 0.65) &
                (dataframe["adx"] > 10) &
                (dataframe["volume"] > dataframe["volume_mean_20"] * 0.6) &
                (dataframe["volume"] > 0)
            ),
            "enter_long"
        ] = 1

        dataframe.loc[
            (
                (dataframe["ema_9"] < dataframe["ema_21"]) &
                (dataframe["close"] < dataframe["ema_50"]) &
                (dataframe["rsi"] < 55) &
                (dataframe["rsi"] > 32) &
                (dataframe["bb_percent"] > 0.35) &
                (dataframe["adx"] > 10) &
                (dataframe["volume"] > dataframe["volume_mean_20"] * 0.6) &
                (dataframe["volume"] > 0)
            ),
            "enter_short"
        ] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (
                    qtpylib.crossed_below(dataframe["ema_9"], dataframe["ema_21"]) |
                    (dataframe["rsi"] > 72) |
                    (dataframe["close"] > dataframe["bb_upperband"])
                ) &
                (dataframe["volume"] > 0)
            ),
            "exit_long"
        ] = 1
        dataframe.loc[
            (
                (
                    qtpylib.crossed_above(dataframe["ema_9"], dataframe["ema_21"]) |
                    (dataframe["rsi"] < 28) |
                    (dataframe["close"] < dataframe["bb_lowerband"])
                ) &
                (dataframe["volume"] > 0)
            ),
            "exit_short"
        ] = 1
        return dataframe

    def leverage(self, pair: str, current_time: datetime, current_rate: float,
                 proposed_leverage: float, max_leverage: float, entry_tag: str | None,
                 side: str, **kwargs) -> float:
        return min(self.leverage_value, max_leverage)
