from datetime import datetime

import numpy as np
import talib.abstract as ta
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy
from pandas import DataFrame


class StrongPullbackContinuation_5m_LongOnly(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "5m"
    can_short = False
    startup_candle_count = 360

    minimal_roi = {"0": 100.0}
    stoploss = -0.30
    trailing_stop = False
    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    leverage_value = 10.0

    breakout_lookback = 24
    breakout_buffer = 0.001
    breakout_recent_window = 12
    min_intraday_gain = 0.05
    min_ret_60m = 0.01
    day_high_proximity = 0.96
    min_volume_accel = 1.2
    max_pullback_volume = 2.0
    restart_min_volume = 1.5
    restart_close_position = 0.70
    max_risk_pct = 0.06
    swing_window = 12
    stop_buffer_atr = 0.5

    take_profit = 0.010
    fast_stop_loss = -0.030
    max_hold_minutes = 45

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["rsi_14"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["atr_14"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr_14"] / dataframe["close"] * 100

        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()
        dataframe["volume_mean_288"] = dataframe["volume"].rolling(288).mean()
        dataframe["volume_ratio_fast"] = dataframe["volume"] / dataframe["volume_mean_20"]
        dataframe["volume_ratio_daily"] = dataframe["volume_mean_20"] / dataframe["volume_mean_288"]

        dataframe["ret_15m"] = dataframe["close"] / dataframe["close"].shift(3) - 1
        dataframe["ret_60m"] = dataframe["close"] / dataframe["close"].shift(12) - 1

        day = dataframe["date"].dt.strftime("%Y-%m-%d")
        day_open = dataframe.groupby(day)["open"].transform("first")
        dataframe["intraday_gain"] = dataframe["close"] / day_open - 1
        dataframe["day_high"] = dataframe.groupby(day)["high"].cummax()
        dataframe["near_day_high"] = dataframe["close"] >= dataframe["day_high"] * self.day_high_proximity

        dataframe["prior_high"] = dataframe["high"].shift(1).rolling(self.breakout_lookback).max()
        breakout_level = dataframe["prior_high"] * (1 + self.breakout_buffer)
        dataframe["breakout"] = dataframe["close"] > breakout_level
        dataframe["breakout_recent"] = dataframe["breakout"].shift(1).rolling(
            self.breakout_recent_window
        ).max() >= 1

        dataframe["pullback_to_prior_high"] = (
            (dataframe["low"] <= dataframe["prior_high"] * 1.005) &
            (dataframe["close"] >= dataframe["prior_high"] * 0.995)
        )
        dataframe["pullback_to_ema21"] = (
            (dataframe["low"] <= dataframe["ema_21"] * 1.005) &
            (dataframe["close"] >= dataframe["ema_21"])
        )
        dataframe["pullback_ok"] = dataframe["pullback_to_prior_high"] | dataframe["pullback_to_ema21"]
        dataframe["pullback_volume_ok"] = dataframe["volume_ratio_fast"] < self.max_pullback_volume

        candle_range = dataframe["high"] - dataframe["low"]
        dataframe["close_position"] = np.where(
            candle_range > 0,
            (dataframe["close"] - dataframe["low"]) / candle_range,
            0,
        )
        dataframe["green_candle"] = dataframe["close"] > dataframe["open"]
        dataframe["red_candle"] = dataframe["close"] < dataframe["open"]
        dataframe["restart"] = (
            (dataframe["green_candle"]) &
            (dataframe["close_position"] >= self.restart_close_position) &
            (dataframe["close"] > dataframe["high"].shift(1)) &
            (dataframe["volume_ratio_fast"] >= self.restart_min_volume) &
            (dataframe["rsi_14"] >= 50) &
            (dataframe["rsi_14"] <= 75)
        )

        local_low = dataframe["low"].shift(1).rolling(self.swing_window).min()
        pullback_low = dataframe["low"].shift(1).rolling(3).min()
        dataframe["long_structure_stop"] = np.minimum(local_low, pullback_low) - dataframe["atr_14"] * self.stop_buffer_atr
        dataframe["long_risk"] = dataframe["close"] - dataframe["long_structure_stop"]
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        strong_context = (
            (dataframe["intraday_gain"] >= self.min_intraday_gain) &
            (dataframe["ret_60m"] >= self.min_ret_60m) &
            (dataframe["near_day_high"]) &
            (dataframe["volume_ratio_daily"] >= self.min_volume_accel) &
            (dataframe["close"] > dataframe["ema_21"]) &
            (dataframe["ema_21"] > dataframe["ema_55"])
        )
        setup = (
            (dataframe["breakout_recent"]) &
            (dataframe["pullback_ok"].shift(1)) &
            (dataframe["pullback_volume_ok"].shift(1)) &
            (dataframe["restart"]) &
            (dataframe["long_risk"] > 0) &
            (dataframe["long_risk"] < dataframe["close"] * self.max_risk_pct) &
            (dataframe["volume"] > 0)
        )
        dataframe.loc[
            strong_context & setup,
            ["enter_long", "enter_tag"],
        ] = (1, "strong_pullback_restart_long")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["exit_long"] = 0
        return dataframe

    def leverage(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_leverage: float,
        max_leverage: float,
        entry_tag: str | None,
        side: str,
        **kwargs,
    ) -> float:
        return min(self.leverage_value, max_leverage)

    def custom_exit(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        **kwargs,
    ) -> str | None:
        dataframe, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if dataframe is None or dataframe.empty:
            return None

        open_rows = dataframe.loc[dataframe["date"] <= trade.open_date_utc]
        if open_rows.empty:
            return None

        entry = open_rows.iloc[-1]
        current = dataframe.iloc[-1]
        held_minutes = (current_time - trade.open_date_utc).total_seconds() / 60

        if current_profit >= self.take_profit:
            return "pullback_take_profit"
        if current_profit <= self.fast_stop_loss:
            return "pullback_fast_stop"

        structure_stop = float(entry.get("long_structure_stop", 0) or 0)
        if structure_stop > 0 and current_rate <= structure_stop:
            return "pullback_structure_stop"

        if held_minutes >= self.max_hold_minutes:
            return "pullback_time_exit_45m"

        if current_profit <= 0:
            if bool(current.get("red_candle", False)):
                return "pullback_red_candle_failure"
            if current_rate < float(current.get("ema_21", current_rate)):
                return "pullback_ema21_failure"
            if float(current.get("ret_15m", 0) or 0) < 0:
                return "pullback_ret15m_failure"

        return None
