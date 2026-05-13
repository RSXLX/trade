# pragma pylint: disable=missing-docstring, invalid-name, pointless-string-statement
# flake8: noqa: F401

from freqtrade.strategy import IStrategy, IntParameter, DecimalParameter, informative
from pandas import DataFrame
import talib.abstract as ta


class FVG_VWAP_Trend(IStrategy):
    """
    FVG + VWAP + trend continuation strategy.

    Long-only crypto spot logic:
    - 1h bullish trend filter.
    - 5m price above rolling VWAP and EMA trend.
    - A bullish FVG forms with volume expansion.
    - Entry waits for FVG retest while price remains above VWAP.

    This variant is designed for trending sessions and avoids weak FVGs below fair value.
    """

    INTERFACE_VERSION = 3
    timeframe = "5m"
    can_short = False
    startup_candle_count = 240

    minimal_roi = {"0": 0.030, "30": 0.018, "90": 0.008, "180": 0}
    stoploss = -0.035

    trailing_stop = True
    trailing_stop_positive = 0.009
    trailing_stop_positive_offset = 0.020
    trailing_only_offset_is_reached = True

    process_only_new_candles = True
    use_exit_signal = True

    vwap_window = IntParameter(24, 120, default=72, space="buy", optimize=True)
    fvg_lookback = IntParameter(3, 20, default=10, space="buy", optimize=True)
    min_gap_atr = DecimalParameter(0.10, 0.70, default=0.28, decimals=2, space="buy", optimize=True)
    min_volume_mult = DecimalParameter(1.0, 2.4, default=1.2, decimals=1, space="buy", optimize=True)
    max_vwap_distance = DecimalParameter(0.002, 0.035, default=0.018, decimals=3, space="buy", optimize=True)

    exit_rsi = IntParameter(66, 84, default=74, space="sell", optimize=True)

    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["trend_ok"] = (
            (dataframe["close"] > dataframe["ema_50"]) &
            (dataframe["ema_50"] > dataframe["ema_200"]) &
            (dataframe["rsi"] > 50)
        ).astype("int")
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()

        typical = (dataframe["high"] + dataframe["low"] + dataframe["close"]) / 3
        pv = typical * dataframe["volume"]
        dataframe["vwap"] = pv.rolling(self.vwap_window.value).sum() / dataframe["volume"].rolling(self.vwap_window.value).sum()
        dataframe["vwap_distance"] = (dataframe["close"] - dataframe["vwap"]) / dataframe["vwap"]

        dataframe["bull_fvg"] = (dataframe["low"] > dataframe["high"].shift(2)).astype("int")
        dataframe["fvg_low"] = dataframe["high"].shift(2)
        dataframe["fvg_high"] = dataframe["low"]
        dataframe["fvg_size"] = dataframe["fvg_high"] - dataframe["fvg_low"]
        dataframe["valid_bull_fvg"] = (
            (dataframe["bull_fvg"] == 1) &
            (dataframe["fvg_size"] > dataframe["atr"] * self.min_gap_atr.value) &
            (dataframe["volume"] > dataframe["volume_mean_20"] * self.min_volume_mult.value) &
            (dataframe["close"] > dataframe["vwap"])
        ).astype("int")

        dataframe["active_fvg_low"] = dataframe["fvg_low"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_fvg_high"] = dataframe["fvg_high"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["fvg_mid"] = (dataframe["active_fvg_low"] + dataframe["active_fvg_high"]) / 2
        dataframe["fvg_retest"] = (
            (dataframe["low"] <= dataframe["active_fvg_high"]) &
            (dataframe["close"] >= dataframe["active_fvg_low"]) &
            (dataframe["close"] > dataframe["fvg_mid"]) &
            (dataframe["close"] > dataframe["vwap"])
        ).astype("int")
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (dataframe["trend_ok_1h"] == 1) &
                (dataframe["ema_21"] > dataframe["ema_55"]) &
                (dataframe["close"] > dataframe["vwap"]) &
                (dataframe["vwap_distance"] < self.max_vwap_distance.value) &
                (dataframe["fvg_retest"] == 1) &
                (dataframe["rsi"] < 68) &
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
                    (dataframe["close"] < dataframe["vwap"]) |
                    (dataframe["close"] < dataframe["ema_55"]) |
                    (dataframe["trend_ok_1h"] == 0)
                ) &
                (dataframe["volume"] > 0)
            ),
            "exit_long"
        ] = 1
        return dataframe

    def custom_stoploss(self, pair: str, trade, current_time, current_rate: float,
                        current_profit: float, **kwargs) -> float:
        if current_profit > 0.035:
            return -0.009
        if current_profit > 0.020:
            return -0.015
        if current_profit > 0.010:
            return -0.022
        return self.stoploss
