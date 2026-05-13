# pragma pylint: disable=missing-docstring, invalid-name
# flake8: noqa: F401

import json
from datetime import datetime
from pathlib import Path

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, DecimalParameter, IntParameter
import pandas as pd
from pandas import DataFrame
import talib.abstract as ta


class WideV2OptPeakLockConfirm360d_TimePairFundingShortRevRelaxed(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "1m"
    can_short = True
    startup_candle_count = 1440

    minimal_roi = {"0": 100.00}
    stoploss = -0.60

    trailing_stop = False
    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    leverage_value = 10.0
    stake_reference = 100.0
    max_loss_usdt = 60.0
    max_hold_minutes = 480
    short_reward_r = 2.0

    min_intraday_gain = DecimalParameter(0.02, 0.20, default=0.03, decimals=2, space="buy", optimize=True)
    high_proximity = DecimalParameter(0.85, 1.00, default=0.90, decimals=2, space="buy", optimize=True)
    min_volume_spike = DecimalParameter(0.50, 3.00, default=0.70, decimals=2, space="buy", optimize=True)
    min_volume_accel = DecimalParameter(0.40, 2.00, default=0.60, decimals=2, space="buy", optimize=True)
    min_third_change = DecimalParameter(0.10, 1.00, default=0.20, decimals=2, space="buy", optimize=True)
    min_top_change = DecimalParameter(0.20, 2.50, default=0.40, decimals=2, space="buy", optimize=True)
    continuation_lookback = IntParameter(3, 30, default=12, space="buy", optimize=True)
    swing_window = IntParameter(4, 60, default=20, space="buy", optimize=True)
    stop_buffer_atr = DecimalParameter(0.02, 0.35, default=0.05, decimals=2, space="sell", optimize=True)
    max_risk_pct = DecimalParameter(0.002, 0.050, default=0.025, decimals=3, space="buy", optimize=True)
    profit_pullback = DecimalParameter(0.20, 0.80, default=0.45, decimals=2, space="sell", optimize=True)
    min_pullback_profit = DecimalParameter(0.10, 2.00, default=0.50, decimals=2, space="sell", optimize=True)
    peak_lock_min_profit = DecimalParameter(0.20, 1.00, default=0.30, decimals=2, space="sell", optimize=True)
    peak_lock_drawdown = DecimalParameter(0.04, 0.15, default=0.08, decimals=2, space="sell", optimize=True)
    peak_lock_volume = DecimalParameter(1.00, 3.00, default=1.50, decimals=2, space="sell", optimize=True)

    blocked_entry_hours = {19, 20, 23}
    blocked_pairs = {
        "AIXBT/USDT:USDT",
        "CYS/USDT:USDT",
        "LUNA2/USDT:USDT",
        "PLAY/USDT:USDT",
    }

    max_funding_rate = DecimalParameter(0.0001, 0.0020, default=0.0005, decimals=4, space="buy", optimize=True)
    hot_intraday_gain = DecimalParameter(0.08, 0.30, default=0.15, decimals=2, space="buy", optimize=True)

    _rankings = None
    _funding_cache = {}

    @staticmethod
    def _funding_filename(pair: str) -> str:
        return pair.replace("/", "_").replace(":", "_") + "-1h-funding_rate.feather"

    @classmethod
    def _load_funding(cls, pair: str):
        if pair not in cls._funding_cache:
            path = Path("/freqtrade/user_data/data/binance/futures") / cls._funding_filename(pair)
            if path.exists():
                funding = pd.read_feather(path)[["date", "open"]].rename(columns={"open": "funding_rate"})
                cls._funding_cache[pair] = funding.sort_values("date")
            else:
                cls._funding_cache[pair] = None
        return cls._funding_cache[pair]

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
        dataframe["day_high"] = dataframe.groupby(day_key)["high"].cummax()
        dataframe["near_day_high"] = dataframe["close"] >= dataframe["day_high"] * self.high_proximity.value

        local_low = dataframe["low"].shift(1).rolling(self.swing_window.value).min()
        local_high = dataframe["high"].shift(1).rolling(self.swing_window.value).max()
        dataframe["long_structure_stop"] = local_low - dataframe["atr"] * self.stop_buffer_atr.value
        dataframe["long_risk"] = dataframe["close"] - dataframe["long_structure_stop"]
        dataframe["short_structure_stop"] = local_high + dataframe["atr"] * self.stop_buffer_atr.value
        dataframe["short_risk"] = dataframe["short_structure_stop"] - dataframe["close"]
        dataframe["long_structure_stop_breached"] = (
            (
                (dataframe["long_structure_stop"] > 0) &
                (dataframe["low"] <= dataframe["long_structure_stop"])
            ).rolling(3).max().fillna(0)
        ).astype("int")

        recent_high = dataframe["high"].shift(1).rolling(self.continuation_lookback.value).max()
        body = (dataframe["close"] - dataframe["open"]).abs()
        candle_range = dataframe["high"] - dataframe["low"]
        dataframe["bullish_continuation"] = (
            (
                (dataframe["close"] > recent_high) |
                ((dataframe["close"] > dataframe["open"]) & (dataframe["close"] > dataframe["ema_21"]))
            ) &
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
        funding = self._load_funding(metadata["pair"])
        if funding is not None and not funding.empty:
            dataframe = pd.merge_asof(
                dataframe.sort_values("date"),
                funding,
                on="date",
                direction="backward",
            )
        else:
            dataframe["funding_rate"] = 0.0
        dataframe["funding_rate"] = dataframe["funding_rate"].fillna(0.0)
        dataframe["is_hot_funding"] = (
            (dataframe["intraday_gain"] >= self.hot_intraday_gain.value) &
            (dataframe["funding_rate"] >= self.max_funding_rate.value)
        ).astype("int")
        dataframe["entry_hour"] = dataframe["date"].dt.hour
        dataframe["is_blocked_hour"] = dataframe["entry_hour"].isin(self.blocked_entry_hours).astype("int")
        dataframe["is_blocked_pair"] = int(metadata["pair"] in self.blocked_pairs)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (dataframe["is_daily_top3_gainer"] == 1) &
                (dataframe["is_blocked_hour"] == 0) &
                (dataframe["is_blocked_pair"] == 0) &
                (dataframe["is_hot_funding"] == 0) &
                (dataframe["daily_third_change"] >= self.min_third_change.value) &
                (dataframe["daily_top_change"] >= self.min_top_change.value) &
                (dataframe["intraday_gain"] >= self.min_intraday_gain.value) &
                (dataframe["near_day_high"]) &
                (dataframe["volume_ratio_fast"] > self.min_volume_spike.value) &
                (dataframe["volume_ratio_daily"] > self.min_volume_accel.value) &
                (dataframe["bullish_continuation"] == 1) &
                (dataframe["long_risk"] > 0) &
                (dataframe["long_risk"] < dataframe["close"] * self.max_risk_pct.value) &
                (dataframe["volume"] > 0)
            ),
            ["enter_long", "enter_tag"]
        ] = (1, "daily_top3_gainer_1m_time_pair_funding")
        short_reversal = (
                (dataframe["is_daily_top3_gainer"] == 1) &
                (dataframe["is_blocked_hour"] == 0) &
                (dataframe["is_blocked_pair"] == 0) &
                (dataframe["is_hot_funding"] == 0) &
                (dataframe["daily_third_change"] >= self.min_third_change.value) &
                (dataframe["daily_top_change"] >= self.min_top_change.value) &
                (dataframe["intraday_gain"] >= self.min_intraday_gain.value) &
                (dataframe["near_day_high"]) &
                (dataframe["volume_ratio_fast"] > self.min_volume_spike.value) &
                (dataframe["volume_ratio_daily"] > self.min_volume_accel.value) &
                (dataframe["long_structure_stop_breached"] == 1) &
                ((dataframe["close"] < dataframe["recent_low_5"]) | (dataframe["close"] < dataframe["ema_9"])) &
                ((dataframe["close"] < dataframe["open"]) | (dataframe["recovery_failed_3"] == 1)) &
                (dataframe["volume_ratio_fast"] > 0.8) &
                (dataframe["short_risk"] > 0) &
                (dataframe["short_risk"] < dataframe["close"] * self.max_risk_pct.value) &
                (dataframe["volume"] > 0)
        )
        dataframe.loc[
            short_reversal,
            ["enter_short", "enter_tag"]
        ] = (1, "structure_stop_reversal_short")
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
        is_short = bool(getattr(trade, "is_short", False))

        if current_profit * self.stake_reference <= -self.max_loss_usdt:
            return "max_loss_60usdt"

        if (current_time - trade.open_date_utc).total_seconds() >= self.max_hold_minutes * 60:
            return "max_hold_12h"

        if is_short:
            structure_stop = float(entry.get("short_structure_stop", 0) or 0)
            risk = structure_stop - trade.open_rate
            if structure_stop > 0 and current_rate >= structure_stop:
                return "structure_stop_short"
            if risk <= 0:
                return None
            target = trade.open_rate - risk * self.short_reward_r
            if current_rate <= target:
                return "take_profit_2r_short"
            return None

        structure_stop = float(entry.get("long_structure_stop", 0) or 0)
        if structure_stop > 0 and current_rate <= structure_stop:
            return "structure_stop_long"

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
