# pragma pylint: disable=missing-docstring, invalid-name, pointless-string-statement
# flake8: noqa: F401

from freqtrade.strategy import IStrategy, IntParameter, DecimalParameter, informative
from pandas import DataFrame
import talib.abstract as ta


class FVG_BOS_Sweep(IStrategy):
    """
    FVG + BOS + liquidity sweep strategy.

    Long-only crypto spot logic:
    - 1h confirms bullish trend.
    - 5m detects a recent liquidity sweep below local lows.
    - Price then breaks short-term structure upward (BOS).
    - A bullish FVG forms and price retests/rejects that FVG.

    This is stricter than plain FVG and aims to reduce low-quality imbalance signals.
    """

    INTERFACE_VERSION = 3
    timeframe = "5m"
    can_short = False
    startup_candle_count = 240

    minimal_roi = {"0": 0.040, "45": 0.025, "120": 0.012, "240": 0}
    stoploss = -0.040

    trailing_stop = True
    trailing_stop_positive = 0.010
    trailing_stop_positive_offset = 0.025
    trailing_only_offset_is_reached = True

    process_only_new_candles = True
    use_exit_signal = True

    swing_window = IntParameter(5, 20, default=10, space="buy", optimize=True)
    sweep_lookback = IntParameter(3, 18, default=8, space="buy", optimize=True)
    bos_lookback = IntParameter(5, 24, default=12, space="buy", optimize=True)
    fvg_lookback = IntParameter(3, 24, default=12, space="buy", optimize=True)
    min_gap_atr = DecimalParameter(0.15, 0.90, default=0.35, decimals=2, space="buy", optimize=True)
    min_volume_mult = DecimalParameter(1.0, 2.5, default=1.2, decimals=1, space="buy", optimize=True)

    exit_rsi = IntParameter(66, 84, default=76, space="sell", optimize=True)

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
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()

        local_low = dataframe["low"].shift(1).rolling(self.swing_window.value).min()
        local_high = dataframe["high"].shift(1).rolling(self.bos_lookback.value).max()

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
                (dataframe["structure_bullish_1h"] == 1) &
                (dataframe["ema_21"] > dataframe["ema_55"]) &
                (dataframe["recent_sweep"] > 0) &
                (dataframe["recent_bos"] > 0) &
                (dataframe["fvg_reject"] == 1) &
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
        if current_profit > 0.045:
            return -0.010
        if current_profit > 0.025:
            return -0.018
        if current_profit > 0.012:
            return -0.026
        return self.stoploss
