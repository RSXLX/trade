# pragma pylint: disable=missing-docstring, invalid-name
# flake8: noqa: F401

import json
from datetime import datetime
from pathlib import Path

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, DecimalParameter, IntParameter
from pandas import DataFrame
import talib.abstract as ta


class DailyMoversVolumeScalp10R_Top3_PriceAction(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "5m"
    can_short = True
    startup_candle_count = 360

    minimal_roi = {"0": 10.00}
    stoploss = -0.30

    trailing_stop = False
    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    leverage_value = 20.0

    reward_r = DecimalParameter(10.0, 10.0, default=10.0, decimals=1, space="sell", optimize=False)
    min_volume_spike = DecimalParameter(1.00, 3.00, default=1.00, decimals=2, space="buy", optimize=True)
    min_volume_accel = DecimalParameter(0.80, 2.00, default=0.90, decimals=2, space="buy", optimize=True)
    continuation_lookback = IntParameter(3, 12, default=6, space="buy", optimize=True)
    swing_window = IntParameter(4, 20, default=8, space="buy", optimize=True)
    stop_buffer_atr = DecimalParameter(0.02, 0.35, default=0.08, decimals=2, space="sell", optimize=True)
    max_risk_pct = DecimalParameter(0.002, 0.020, default=0.012, decimals=3, space="buy", optimize=True)

    _rankings = None

    @classmethod
    def _load_rankings(cls):
        if cls._rankings is None:
            path = Path('/freqtrade/user_data/daily_movers_top3_5m.json')
            cls._rankings = json.loads(path.read_text())
        return cls._rankings

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)

        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()
        dataframe["volume_mean_288"] = dataframe["volume"].rolling(288).mean()
        dataframe["volume_ratio_fast"] = dataframe["volume"] / dataframe["volume_mean_20"]
        dataframe["volume_ratio_daily"] = dataframe["volume_mean_20"] / dataframe["volume_mean_288"]

        local_low = dataframe["low"].shift(1).rolling(self.swing_window.value).min()
        local_high = dataframe["high"].shift(1).rolling(self.swing_window.value).max()
        dataframe["long_structure_stop"] = local_low - dataframe["atr"] * self.stop_buffer_atr.value
        dataframe["short_structure_stop"] = local_high + dataframe["atr"] * self.stop_buffer_atr.value
        dataframe["long_risk"] = dataframe["close"] - dataframe["long_structure_stop"]
        dataframe["short_risk"] = dataframe["short_structure_stop"] - dataframe["close"]

        recent_high = dataframe["high"].shift(1).rolling(self.continuation_lookback.value).max()
        recent_low = dataframe["low"].shift(1).rolling(self.continuation_lookback.value).min()
        body = (dataframe["close"] - dataframe["open"]).abs()
        candle_range = dataframe["high"] - dataframe["low"]
        dataframe["bullish_continuation"] = (
            (
                (dataframe["close"] > recent_high) |
                ((dataframe["close"] > dataframe["open"]) & (dataframe["close"] > dataframe["ema_21"]))
            ) &
            (body > candle_range * 0.35)
        ).astype("int")
        dataframe["bearish_continuation"] = (
            (
                (dataframe["close"] < recent_low) |
                ((dataframe["close"] < dataframe["open"]) & (dataframe["close"] < dataframe["ema_21"]))
            ) &
            (body > candle_range * 0.35)
        ).astype("int")

        rankings = self._load_rankings()
        pair = metadata["pair"]
        dates = dataframe["date"].dt.strftime("%Y-%m-%dT%H:%M:%S")
        dataframe["is_top3_gainer"] = dates.map(lambda d: pair in rankings.get(d, {}).get("gainers", [])).astype("int")
        dataframe["is_top3_loser"] = dates.map(lambda d: pair in rankings.get(d, {}).get("losers", [])).astype("int")
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (dataframe["is_top3_gainer"] == 1) &
                (dataframe["volume_ratio_fast"] > self.min_volume_spike.value) &
                (dataframe["volume_ratio_daily"] > self.min_volume_accel.value) &
                (dataframe["bullish_continuation"] == 1) &
                (dataframe["long_risk"] > 0) &
                (dataframe["long_risk"] < dataframe["close"] * self.max_risk_pct.value) &
                (dataframe["volume"] > 0)
            ),
            ["enter_long", "enter_tag"]
        ] = (1, "top3_gainer_price_action")

        dataframe.loc[
            (
                (dataframe["is_top3_loser"] == 1) &
                (dataframe["volume_ratio_fast"] > self.min_volume_spike.value) &
                (dataframe["volume_ratio_daily"] > self.min_volume_accel.value) &
                (dataframe["bearish_continuation"] == 1) &
                (dataframe["short_risk"] > 0) &
                (dataframe["short_risk"] < dataframe["close"] * self.max_risk_pct.value) &
                (dataframe["volume"] > 0)
            ),
            ["enter_short", "enter_tag"]
        ] = (1, "top3_loser_price_action")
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
        is_short = bool(getattr(trade, "is_short", False))

        if is_short:
            structure_stop = float(entry.get("short_structure_stop", 0) or 0)
            if structure_stop <= trade.open_rate:
                return None
            risk = structure_stop - trade.open_rate
            target = trade.open_rate - risk * float(self.reward_r.value)
            if current_rate <= target and current_profit > 0:
                return "take_profit_10r_short"
            if current_rate >= structure_stop:
                return "structure_stop_short"
            return None

        structure_stop = float(entry.get("long_structure_stop", 0) or 0)
        if structure_stop <= 0 or trade.open_rate <= structure_stop:
            return None
        risk = trade.open_rate - structure_stop
        target = trade.open_rate + risk * float(self.reward_r.value)
        if current_rate >= target and current_profit > 0:
            return "take_profit_10r_long"
        if current_rate <= structure_stop:
            return "structure_stop_long"
        return None
