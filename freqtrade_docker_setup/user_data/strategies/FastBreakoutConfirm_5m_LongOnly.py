import json
from datetime import datetime
from pathlib import Path

import numpy as np
import talib.abstract as ta
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy
from pandas import DataFrame


class FastBreakoutConfirm_5m_LongOnly(IStrategy):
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
    min_volume_spike = 2.0
    min_volume_accel = 1.2
    min_intraday_gain = 0.02
    min_ret_60m = 0.005
    min_third_change = 0.0
    min_top_change = 0.0
    high_proximity = 0.98
    close_position_min = 0.75
    min_body_pct = 0.20
    max_risk_pct = 0.06
    swing_window = 12
    stop_buffer_atr = 0.5
    require_confirmation = True
    require_daily_top3 = False

    take_profit = 0.010
    fast_stop_loss = -0.030
    max_hold_minutes = 30

    _rankings = None

    @classmethod
    def _load_rankings(cls):
        if cls._rankings is not None:
            return cls._rankings

        for path in (
            Path("/freqtrade/user_data/daily_top3_gainers_360d_with_heat_from_5m.json"),
            Path("/freqtrade/user_data/daily_top3_gainers_180d_with_heat_from_1m.json"),
            Path("/freqtrade/user_data/daily_movers_top3_5m.json"),
        ):
            if path.exists():
                cls._rankings = json.loads(path.read_text())
                return cls._rankings

        cls._rankings = {}
        return cls._rankings

    @staticmethod
    def _ranked_pairs(entry):
        if not isinstance(entry, dict):
            return []
        return entry.get("pairs") or entry.get("gainers") or []

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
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
        dataframe["near_day_high"] = dataframe["close"] >= dataframe["day_high"] * self.high_proximity

        dataframe["prior_high"] = dataframe["high"].shift(1).rolling(self.breakout_lookback).max()
        breakout_level = dataframe["prior_high"] * (1 + self.breakout_buffer)
        dataframe["breakout"] = (dataframe["close"] > breakout_level) & (dataframe["high"] >= breakout_level)
        dataframe["green_candle"] = dataframe["close"] > dataframe["open"]

        candle_range = dataframe["high"] - dataframe["low"]
        dataframe["close_near_candle_high"] = dataframe["close"] >= (
            dataframe["low"] + candle_range * self.close_position_min
        )
        dataframe["body_pct"] = np.where(
            candle_range > 0,
            (dataframe["close"] - dataframe["open"]).abs() / candle_range,
            0,
        )

        local_low = dataframe["low"].shift(1).rolling(self.swing_window).min()
        dataframe["long_structure_stop"] = local_low - dataframe["atr_14"] * self.stop_buffer_atr
        dataframe["long_risk"] = dataframe["close"] - dataframe["long_structure_stop"]

        rankings = self._load_rankings()
        pair = metadata["pair"]
        dataframe["is_daily_top3_gainer"] = day.map(
            lambda d: pair in self._ranked_pairs(rankings.get(d, {}))
        ).astype("int")
        dataframe["daily_third_change"] = day.map(
            lambda d: rankings.get(d, {}).get("third_change", 0.0)
        ).astype("float")
        dataframe["daily_top_change"] = day.map(
            lambda d: rankings.get(d, {}).get("top_change", 0.0)
        ).astype("float")
        dataframe["has_daily_ranking"] = 1 if rankings else 0

        ranking_filter = (
            (dataframe["is_daily_top3_gainer"] == 1) |
            (dataframe["has_daily_ranking"] == 0) |
            (not self.require_daily_top3)
        )
        strength_filter = (
            ranking_filter &
            (dataframe["daily_third_change"] >= self.min_third_change) &
            (dataframe["daily_top_change"] >= self.min_top_change) &
            (dataframe["intraday_gain"] >= self.min_intraday_gain) &
            (dataframe["ret_60m"] >= self.min_ret_60m)
        )
        trend_filter = (
            (dataframe["close"] > dataframe["ema_21"]) &
            (dataframe["ema_21"] > dataframe["ema_55"])
        )
        breakout_filter = (
            (dataframe["breakout"]) &
            (dataframe["near_day_high"]) &
            (dataframe["close_near_candle_high"]) &
            (dataframe["green_candle"]) &
            (dataframe["body_pct"] >= self.min_body_pct)
        )
        volume_filter = (
            (dataframe["volume_ratio_fast"] >= self.min_volume_spike) &
            (dataframe["volume_ratio_daily"] >= self.min_volume_accel) &
            (dataframe["volume"] > 0)
        )
        risk_filter = (
            (dataframe["long_risk"] > 0) &
            (dataframe["long_risk"] < dataframe["close"] * self.max_risk_pct)
        )

        dataframe["raw_breakout_signal"] = (
            strength_filter & trend_filter & breakout_filter & volume_filter & risk_filter
        )
        dataframe["confirmed_breakout_signal"] = (
            (dataframe["raw_breakout_signal"].shift(1) == 1) &
            (dataframe["close"] > dataframe["close"].shift(1)) &
            (dataframe["close"] >= dataframe["prior_high"].shift(1)) &
            (dataframe["near_day_high"]) &
            strength_filter & trend_filter & volume_filter & risk_filter
        )
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        signal_column = "confirmed_breakout_signal" if self.require_confirmation else "raw_breakout_signal"
        dataframe.loc[
            dataframe[signal_column],
            ["enter_long", "enter_tag"],
        ] = (1, "fast_breakout_confirm_long")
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
            return "fast_take_profit"
        if current_profit <= self.fast_stop_loss:
            return "fast_stop_loss"

        structure_stop = float(entry.get("long_structure_stop", 0) or 0)
        if structure_stop > 0 and current_rate <= structure_stop:
            return "structure_stop_long"

        if held_minutes >= self.max_hold_minutes:
            return "time_exit_30m"

        if current_profit <= 0:
            if bool(current.get("green_candle", True)) is False:
                return "red_candle_failure"
            if current_rate < float(current.get("ema_21", current_rate)):
                return "ema21_failure"
            if float(current.get("ret_15m", 0) or 0) < 0:
                return "ret15m_failure"

        return None
