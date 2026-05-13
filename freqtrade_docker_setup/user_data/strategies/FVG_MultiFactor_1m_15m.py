# pragma pylint: disable=missing-docstring, invalid-name, pointless-string-statement
# flake8: noqa: F401

from datetime import datetime
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, DecimalParameter, IntParameter, informative
from pandas import DataFrame
import talib.abstract as ta


class FVG_MultiFactor_1m_15m(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "1m"
    can_short = True
    startup_candle_count = 240

    minimal_roi = {"0": 0.50}
    stoploss = -0.08

    trailing_stop = False
    process_only_new_candles = True
    use_exit_signal = False
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    leverage_value = 100.0
    reward_r = DecimalParameter(5.0, 5.0, default=5.0, decimals=1, space="sell", optimize=False)

    swing_window = IntParameter(4, 16, default=8, space="buy", optimize=True)
    fvg_lookback = IntParameter(4, 40, default=24, space="buy", optimize=True)
    min_gap_atr = DecimalParameter(0.01, 0.50, default=0.03, decimals=2, space="buy", optimize=True)
    min_volume_mult = DecimalParameter(0.5, 2.0, default=1.2, decimals=1, space="buy", optimize=True)
    min_adx_15m = IntParameter(5, 30, default=22, space="buy", optimize=True)
    long_rsi_min = IntParameter(35, 60, default=42, space="buy", optimize=True)
    long_rsi_max = IntParameter(55, 80, default=72, space="buy", optimize=True)
    short_rsi_min = IntParameter(20, 45, default=28, space="buy", optimize=True)
    short_rsi_max = IntParameter(40, 65, default=58, space="buy", optimize=True)
    kdj_low = IntParameter(10, 80, default=45, space="buy", optimize=True)
    kdj_high = IntParameter(20, 90, default=55, space="buy", optimize=True)
    stop_buffer_atr = DecimalParameter(0.02, 0.30, default=0.06, decimals=2, space="sell", optimize=True)
    max_risk_pct = DecimalParameter(0.001, 0.020, default=0.002, decimals=4, space="buy", optimize=True)

    @informative("15m")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["trend_long"] = ((dataframe["close"] > dataframe["ema_50"]) & (dataframe["rsi"] > 45)).astype("int")
        dataframe["trend_short"] = ((dataframe["close"] < dataframe["ema_50"]) & (dataframe["rsi"] < 55)).astype("int")
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()

        macd = ta.MACD(dataframe, fastperiod=12, slowperiod=26, signalperiod=9)
        dataframe["macd"] = macd["macd"]
        dataframe["macdsignal"] = macd["macdsignal"]
        dataframe["macdhist"] = macd["macdhist"]

        stoch = ta.STOCH(dataframe, fastk_period=9, slowk_period=3, slowd_period=3)
        dataframe["kdj_k"] = stoch["slowk"]
        dataframe["kdj_d"] = stoch["slowd"]
        dataframe["kdj_j"] = 3 * dataframe["kdj_k"] - 2 * dataframe["kdj_d"]

        local_low = dataframe["low"].shift(1).rolling(self.swing_window.value).min()
        local_high = dataframe["high"].shift(1).rolling(self.swing_window.value).max()
        dataframe["local_low"] = local_low
        dataframe["local_high"] = local_high

        dataframe["bull_fvg"] = (dataframe["low"] > dataframe["high"].shift(2)).astype("int")
        dataframe["bull_fvg_low"] = dataframe["high"].shift(2)
        dataframe["bull_fvg_high"] = dataframe["low"]
        dataframe["bull_fvg_size"] = dataframe["bull_fvg_high"] - dataframe["bull_fvg_low"]
        dataframe["valid_bull_fvg"] = ((dataframe["bull_fvg"] == 1) & (dataframe["bull_fvg_size"] > dataframe["atr"] * self.min_gap_atr.value)).astype("int")

        dataframe["bear_fvg"] = (dataframe["high"] < dataframe["low"].shift(2)).astype("int")
        dataframe["bear_fvg_low"] = dataframe["high"]
        dataframe["bear_fvg_high"] = dataframe["low"].shift(2)
        dataframe["bear_fvg_size"] = dataframe["bear_fvg_high"] - dataframe["bear_fvg_low"]
        dataframe["valid_bear_fvg"] = ((dataframe["bear_fvg"] == 1) & (dataframe["bear_fvg_size"] > dataframe["atr"] * self.min_gap_atr.value)).astype("int")

        dataframe["active_bull_low"] = dataframe["bull_fvg_low"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_bull_high"] = dataframe["bull_fvg_high"].where(dataframe["valid_bull_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_bull_mid"] = (dataframe["active_bull_low"] + dataframe["active_bull_high"]) / 2
        dataframe["active_bear_low"] = dataframe["bear_fvg_low"].where(dataframe["valid_bear_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_bear_high"] = dataframe["bear_fvg_high"].where(dataframe["valid_bear_fvg"] == 1).ffill(limit=self.fvg_lookback.value)
        dataframe["active_bear_mid"] = (dataframe["active_bear_low"] + dataframe["active_bear_high"]) / 2

        dataframe["long_structure_stop"] = dataframe[["active_bull_low", "local_low"]].min(axis=1) - dataframe["atr"] * self.stop_buffer_atr.value
        dataframe["short_structure_stop"] = dataframe[["active_bear_high", "local_high"]].max(axis=1) + dataframe["atr"] * self.stop_buffer_atr.value
        dataframe["long_risk"] = dataframe["close"] - dataframe["long_structure_stop"]
        dataframe["short_risk"] = dataframe["short_structure_stop"] - dataframe["close"]

        dataframe["bull_reject"] = ((dataframe["low"] <= dataframe["active_bull_high"]) & (dataframe["close"] > dataframe["active_bull_mid"])).astype("int")
        dataframe["bear_reject"] = ((dataframe["high"] >= dataframe["active_bear_low"]) & (dataframe["close"] < dataframe["active_bear_mid"])).astype("int")
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        if metadata.get("pair") != "BTC/USDT:USDT":
            return dataframe

        dataframe.loc[
            (
                (dataframe["trend_long_15m"] == 1) &
                (dataframe["adx_15m"] >= self.min_adx_15m.value) &
                (dataframe["ema_21"] > dataframe["ema_55"]) &
                (dataframe["macd"] > dataframe["macdsignal"]) &
                (dataframe["macdhist"] > dataframe["macdhist"].shift(1)) &
                (dataframe["kdj_k"] > dataframe["kdj_d"]) &
                (dataframe["kdj_k"] < self.kdj_low.value) &
                (dataframe["rsi"] >= self.long_rsi_min.value) &
                (dataframe["rsi"] <= self.long_rsi_max.value) &
                (dataframe["bull_reject"] == 1) &
                (dataframe["volume"] > dataframe["volume_mean_20"] * self.min_volume_mult.value) &
                (dataframe["long_risk"] > 0) &
                (dataframe["long_risk"] < dataframe["close"] * self.max_risk_pct.value) &
                (dataframe["volume"] > 0)
            ),
            "enter_long"
        ] = 1

        dataframe.loc[
            (
                (dataframe["trend_short_15m"] == 1) &
                (dataframe["adx_15m"] >= self.min_adx_15m.value) &
                (dataframe["ema_21"] < dataframe["ema_55"]) &
                (dataframe["macd"] < dataframe["macdsignal"]) &
                (dataframe["macdhist"] < dataframe["macdhist"].shift(1)) &
                (dataframe["kdj_k"] < dataframe["kdj_d"]) &
                (dataframe["kdj_k"] > self.kdj_high.value) &
                (dataframe["rsi"] >= self.short_rsi_min.value) &
                (dataframe["rsi"] <= self.short_rsi_max.value) &
                (dataframe["bear_reject"] == 1) &
                (dataframe["volume"] > dataframe["volume_mean_20"] * self.min_volume_mult.value) &
                (dataframe["short_risk"] > 0) &
                (dataframe["short_risk"] < dataframe["close"] * self.max_risk_pct.value) &
                (dataframe["volume"] > 0)
            ),
            "enter_short"
        ] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[((dataframe["close"] < dataframe["long_structure_stop"]) & (dataframe["volume"] > 0)), "exit_long"] = 1
        dataframe.loc[((dataframe["close"] > dataframe["short_structure_stop"]) & (dataframe["volume"] > 0)), "exit_short"] = 1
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

        open_rows = dataframe.loc[dataframe["date"] <= trade.open_date_utc]
        if open_rows.empty:
            return None
        entry = open_rows.iloc[-1]
        is_short = bool(getattr(trade, "is_short", False))

        if is_short:
            structure_stop = float(entry.get("short_structure_stop", 0) or 0)
            if structure_stop <= trade.open_rate:
                return None
            risk = structure_stop - trade.open_rate
            target = trade.open_rate - (risk * float(self.reward_r.value))
            if current_rate <= target and current_profit > 0:
                return "take_profit_5r_short"
            if current_rate >= structure_stop:
                return "structure_stop_short"
            return None

        structure_stop = float(entry.get("long_structure_stop", 0) or 0)
        if structure_stop <= 0 or trade.open_rate <= structure_stop:
            return None
        risk = trade.open_rate - structure_stop
        target = trade.open_rate + (risk * float(self.reward_r.value))
        if current_rate >= target and current_profit > 0:
            return "take_profit_5r_long"
        if current_rate <= structure_stop:
            return "structure_stop_long"
        return None
