# pragma pylint: disable=missing-docstring, invalid-name, pointless-string-statement
# flake8: noqa: F401

from freqtrade.strategy import IStrategy, IntParameter, DecimalParameter, informative
from pandas import DataFrame
import talib.abstract as ta


class FVG_OrderBlock_Momentum(IStrategy):
    """
    FVG + simple order-block proxy + momentum continuation strategy.

    Long-only crypto spot logic:
    - 1h trend is bullish.
    - 5m bullish impulse creates a bullish FVG.
    - The candle before impulse is treated as a simple bullish order-block proxy.
    - Entry waits for price to retest the overlap area between FVG and the order-block zone.

    This is a systematic approximation of discretionary ICT/SMC logic, designed for backtesting.
    """

    INTERFACE_VERSION = 3
    timeframe = "5m"
    can_short = False
    startup_candle_count = 240

    minimal_roi = {"0": 0.045, "60": 0.025, "150": 0.012, "300": 0}
    stoploss = -0.050

    trailing_stop = True
    trailing_stop_positive = 0.012
    trailing_stop_positive_offset = 0.030
    trailing_only_offset_is_reached = True

    process_only_new_candles = True
    use_exit_signal = True

    fvg_lookback = IntParameter(4, 30, default=14, space="buy", optimize=True)
    min_gap_atr = DecimalParameter(0.18, 1.00, default=0.40, decimals=2, space="buy", optimize=True)
    impulse_atr = DecimalParameter(0.60, 2.50, default=1.10, decimals=2, space="buy", optimize=True)
    min_volume_mult = DecimalParameter(1.1, 3.0, default=1.5, decimals=1, space="buy", optimize=True)
    max_rsi = IntParameter(54, 72, default=66, space="buy", optimize=True)

    exit_rsi = IntParameter(68, 86, default=78, space="sell", optimize=True)

    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["trend_ok"] = (
            (dataframe["close"] > dataframe["ema_50"]) &
            (dataframe["ema_50"] > dataframe["ema_200"]) &
            (dataframe["rsi"] > 52) &
            (dataframe["adx"] > 16)
        ).astype("int")
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()
        dataframe["body"] = (dataframe["close"] - dataframe["open"]).abs()

        dataframe["bull_impulse"] = (
            (dataframe["close"] > dataframe["open"]) &
            (dataframe["body"] > dataframe["atr"] * self.impulse_atr.value) &
            (dataframe["volume"] > dataframe["volume_mean_20"] * self.min_volume_mult.value)
        ).astype("int")

        dataframe["bull_fvg"] = (dataframe["low"] > dataframe["high"].shift(2)).astype("int")
        dataframe["fvg_low"] = dataframe["high"].shift(2)
        dataframe["fvg_high"] = dataframe["low"]
        dataframe["fvg_size"] = dataframe["fvg_high"] - dataframe["fvg_low"]
        dataframe["valid_setup"] = (
            (dataframe["bull_impulse"] == 1) &
            (dataframe["bull_fvg"] == 1) &
            (dataframe["fvg_size"] > dataframe["atr"] * self.min_gap_atr.value)
        ).astype("int")

        # Simple bullish order-block proxy: previous candle range before impulse.
        dataframe["ob_low_raw"] = dataframe["low"].shift(1)
        dataframe["ob_high_raw"] = dataframe["high"].shift(1)
        dataframe["active_fvg_low"] = dataframe["fvg_low"].where(dataframe["valid_setup"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_fvg_high"] = dataframe["fvg_high"].where(dataframe["valid_setup"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_ob_low"] = dataframe["ob_low_raw"].where(dataframe["valid_setup"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_ob_high"] = dataframe["ob_high_raw"].where(dataframe["valid_setup"] == 1).ffill(limit=self.fvg_lookback.value)

        dataframe["zone_low"] = dataframe[["active_fvg_low", "active_ob_low"]].max(axis=1)
        dataframe["zone_high"] = dataframe[["active_fvg_high", "active_ob_high"]].min(axis=1)
        dataframe["has_overlap"] = (dataframe["zone_high"] > dataframe["zone_low"]).astype("int")
        dataframe["zone_mid"] = (dataframe["zone_low"] + dataframe["zone_high"]) / 2
        dataframe["zone_retest"] = (
            (dataframe["has_overlap"] == 1) &
            (dataframe["low"] <= dataframe["zone_high"]) &
            (dataframe["close"] >= dataframe["zone_low"]) &
            (dataframe["close"] > dataframe["zone_mid"]) &
            (dataframe["close"] > dataframe["open"])
        ).astype("int")
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (dataframe["trend_ok_1h"] == 1) &
                (dataframe["ema_21"] > dataframe["ema_55"]) &
                (dataframe["zone_retest"] == 1) &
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
                    (dataframe["trend_ok_1h"] == 0)
                ) &
                (dataframe["volume"] > 0)
            ),
            "exit_long"
        ] = 1
        return dataframe

    def custom_stoploss(self, pair: str, trade, current_time, current_rate: float,
                        current_profit: float, **kwargs) -> float:
        if current_profit > 0.050:
            return -0.012
        if current_profit > 0.030:
            return -0.020
        if current_profit > 0.015:
            return -0.030
        return self.stoploss
