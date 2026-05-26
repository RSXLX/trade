# pragma pylint: disable=missing-docstring, invalid-name
# flake8: noqa: F401

import json
from datetime import datetime
from pathlib import Path

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, DecimalParameter, IntParameter
from pandas import DataFrame
import talib.abstract as ta


class WideV2OptPeakLockConfirm360d_Top3PullbackReclaim30d(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "1m"
    can_short = False
    startup_candle_count = 1440

    minimal_roi = {"0": 100.00}
    stoploss = -0.60

    trailing_stop = False
    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    leverage_value = 7.0
    stake_reference = 100.0
    max_loss_usdt = 30.0
    hard_stop_profit = -0.30
    max_hold_minutes = 180

    min_intraday_gain = DecimalParameter(0.03, 0.20, default=0.08, decimals=2, space="buy", optimize=True)
    min_volume_spike = DecimalParameter(0.20, 2.00, default=0.50, decimals=2, space="buy", optimize=True)
    min_volume_accel = DecimalParameter(0.20, 2.00, default=0.50, decimals=2, space="buy", optimize=True)
    min_third_change = DecimalParameter(0.05, 0.50, default=0.10, decimals=2, space="buy", optimize=True)
    min_top_change = DecimalParameter(0.10, 1.00, default=0.20, decimals=2, space="buy", optimize=True)
    continuation_lookback = IntParameter(3, 20, default=5, space="buy", optimize=True)
    pullback_lookback = IntParameter(5, 60, default=30, space="buy", optimize=True)
    swing_window = IntParameter(4, 60, default=20, space="buy", optimize=True)
    stop_buffer_atr = DecimalParameter(0.02, 0.35, default=0.05, decimals=2, space="sell", optimize=True)
    max_risk_pct = DecimalParameter(0.002, 0.030, default=0.015, decimals=3, space="buy", optimize=True)
    max_risk_atr = DecimalParameter(1.00, 8.00, default=4.50, decimals=2, space="buy", optimize=True)
    max_entry_extension = DecimalParameter(0.010, 0.080, default=0.040, decimals=3, space="buy", optimize=True)
    profit_pullback = DecimalParameter(0.20, 0.80, default=0.45, decimals=2, space="sell", optimize=True)
    min_pullback_profit = DecimalParameter(0.10, 2.00, default=0.50, decimals=2, space="sell", optimize=True)
    peak_lock_min_profit = DecimalParameter(0.20, 1.00, default=0.30, decimals=2, space="sell", optimize=True)
    peak_lock_drawdown = DecimalParameter(0.04, 0.15, default=0.08, decimals=2, space="sell", optimize=True)
    peak_lock_volume = DecimalParameter(1.00, 3.00, default=1.50, decimals=2, space="sell", optimize=True)

    _rankings = None

    @classmethod
    def _load_rankings(cls):
        if cls._rankings is None:
            path = Path('/freqtrade/user_data/daily_top3_gainers_360d_with_heat_from_5m.json')
            cls._rankings = json.loads(path.read_text())
        return cls._rankings

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_9"] = ta.EMA(dataframe, timeperiod=9)
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)

        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()
        dataframe["volume_mean_1440"] = dataframe["volume"].rolling(1440).mean()
        dataframe["volume_ratio_fast"] = dataframe["volume"] / dataframe["volume_mean_20"]
        dataframe["volume_ratio_daily"] = dataframe["volume_mean_20"] / dataframe["volume_mean_1440"]

        day_key = dataframe["date"].dt.strftime("%Y-%m-%d")
        day_open = dataframe.groupby(day_key)["open"].transform("first")
        dataframe["intraday_gain"] = dataframe["close"] / day_open - 1

        local_low = dataframe["low"].shift(1).rolling(self.swing_window.value).min()
        dataframe["long_structure_stop"] = local_low - dataframe["atr"] * self.stop_buffer_atr.value
        dataframe["long_risk"] = dataframe["close"] - dataframe["long_structure_stop"]
        dataframe["long_risk_atr"] = dataframe["long_risk"] / dataframe["atr"]
        dataframe["entry_not_overextended"] = (
            dataframe["close"] <= dataframe["ema_21"] * (1 + self.max_entry_extension.value)
        ).astype("int")

        recent_high = dataframe["high"].shift(1).rolling(self.continuation_lookback.value).max()
        body = (dataframe["close"] - dataframe["open"]).abs()
        candle_range = dataframe["high"] - dataframe["low"]
        dataframe["pullback_recent"] = (
            (
                (dataframe["low"] <= dataframe["ema_21"]) |
                (dataframe["close"] < dataframe["ema_9"])
            ).rolling(self.pullback_lookback.value).max().fillna(0)
        ).astype("int")
        dataframe["ema_reclaim"] = (
            (dataframe["close"] > dataframe["ema_9"]) &
            (dataframe["close"] > dataframe["ema_21"]) &
            (dataframe["ema_9"] >= dataframe["ema_21"])
        ).astype("int")
        dataframe["second_strength"] = (
            (dataframe["close"] > dataframe["open"]) &
            (dataframe["close"] > recent_high) &
            (body > candle_range * 0.20)
        ).astype("int")

        dataframe["recent_low_5"] = dataframe["low"].shift(1).rolling(5).min()
        dataframe["recent_high_3"] = dataframe["high"].rolling(3).max()
        dataframe["below_ema9_3"] = (dataframe["close"] < dataframe["ema_9"]).rolling(3).sum()
        dataframe["bearish_volume_3"] = (
            (dataframe["close"] < dataframe["open"]) &
            (dataframe["volume_ratio_fast"] > self.peak_lock_volume.value)
        ).rolling(3).sum()
        dataframe["recovery_failed_3"] = (
            (dataframe["below_ema9_3"] >= 2) &
            (dataframe["close"] < dataframe["recent_low_5"]) &
            (dataframe["bearish_volume_3"] >= 1)
        ).astype("int")

        rankings = self._load_rankings()
        pair = metadata["pair"]
        days = dataframe["date"].dt.strftime("%Y-%m-%d")
        dataframe["is_daily_top3_gainer"] = days.map(lambda d: pair in rankings.get(d, {}).get("pairs", [])).astype("int")
        dataframe["daily_third_change"] = days.map(lambda d: rankings.get(d, {}).get("third_change", 0.0)).astype("float")
        dataframe["daily_top_change"] = days.map(lambda d: rankings.get(d, {}).get("top_change", 0.0)).astype("float")
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (dataframe["is_daily_top3_gainer"] == 1) &
                (dataframe["daily_third_change"] >= self.min_third_change.value) &
                (dataframe["daily_top_change"] >= self.min_top_change.value) &
                (dataframe["intraday_gain"] >= self.min_intraday_gain.value) &
                (dataframe["pullback_recent"] == 1) &
                (dataframe["ema_reclaim"] == 1) &
                (dataframe["second_strength"] == 1) &
                (dataframe["volume_ratio_fast"] > self.min_volume_spike.value) &
                (dataframe["volume_ratio_daily"] > self.min_volume_accel.value) &
                (dataframe["long_risk"] > 0) &
                (dataframe["long_risk"] < dataframe["close"] * self.max_risk_pct.value) &
                (dataframe["long_risk_atr"] <= self.max_risk_atr.value) &
                (dataframe["entry_not_overextended"] == 1) &
                (dataframe["volume"] > 0)
            ),
            ["enter_long", "enter_tag"]
        ] = (1, "daily_top3_pullback_reclaim_30d")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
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
        latest = dataframe.iloc[-1]
        structure_stop = float(entry.get("long_structure_stop", 0) or 0)
        if current_profit <= self.hard_stop_profit:
            return "hard_stop_30pct"

        if structure_stop > 0 and current_rate <= structure_stop:
            return "structure_stop_long"

        if current_profit * self.stake_reference <= -self.max_loss_usdt:
            return "max_loss_30usdt"

        if (current_time - trade.open_date_utc).total_seconds() >= self.max_hold_minutes * 60:
            return "max_hold_3h"

        max_rate = float(getattr(trade, "max_rate", 0) or 0)
        if max_rate <= trade.open_rate:
            return None

        peak_profit = (max_rate / trade.open_rate - 1) * self.leverage_value
        peak_drawdown = 1 - current_rate / max_rate
        if (
            peak_profit >= float(self.peak_lock_min_profit.value) and
            current_profit > 0 and
            peak_drawdown >= float(self.peak_lock_drawdown.value) and
            int(latest.get("recovery_failed_3", 0) or 0) == 1
        ):
            return "peak_lock_confirm"

        if peak_profit < float(self.min_pullback_profit.value):
            return None

        giveback = peak_profit - current_profit
        if giveback >= peak_profit * float(self.profit_pullback.value):
            return "profit_pullback_60pct"
        return None
