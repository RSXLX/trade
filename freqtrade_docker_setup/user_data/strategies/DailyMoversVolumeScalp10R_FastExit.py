# pragma pylint: disable=missing-docstring, invalid-name
# flake8: noqa: F401

from datetime import datetime

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, DecimalParameter, IntParameter
from pandas import DataFrame
import talib.abstract as ta


class DailyMoversVolumeScalp10R_FastExit(IStrategy):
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
    min_daily_gain = DecimalParameter(0.020, 0.120, default=0.020, decimals=3, space="buy", optimize=True)
    min_daily_loss = DecimalParameter(0.020, 0.120, default=0.020, decimals=3, space="buy", optimize=True)
    min_volume_spike = DecimalParameter(1.20, 4.00, default=1.20, decimals=2, space="buy", optimize=True)
    min_volume_accel = DecimalParameter(1.00, 3.00, default=1.05, decimals=2, space="buy", optimize=True)
    min_adx = IntParameter(10, 35, default=10, space="buy", optimize=True)
    swing_window = IntParameter(6, 20, default=10, space="buy", optimize=True)
    stop_buffer_atr = DecimalParameter(0.02, 0.35, default=0.12, decimals=2, space="sell", optimize=True)
    max_risk_pct = DecimalParameter(0.001, 0.010, default=0.006, decimals=3, space="buy", optimize=True)

    allowed_pairs = {"BTC/USDT:USDT", "ETH/USDT:USDT", "XRP/USDT:USDT"}

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_9"] = ta.EMA(dataframe, timeperiod=9)
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)

        dataframe["daily_change"] = (dataframe["close"] / dataframe["close"].shift(288)) - 1
        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()
        dataframe["volume_mean_288"] = dataframe["volume"].rolling(288).mean()
        dataframe["volume_ratio_fast"] = dataframe["volume"] / dataframe["volume_mean_20"]
        dataframe["volume_ratio_daily"] = dataframe["volume_mean_20"] / dataframe["volume_mean_288"]

        local_low = dataframe["low"].shift(1).rolling(self.swing_window.value).min()
        local_high = dataframe["high"].shift(1).rolling(self.swing_window.value).max()
        dataframe["local_low"] = local_low
        dataframe["local_high"] = local_high
        dataframe["long_structure_stop"] = local_low - dataframe["atr"] * self.stop_buffer_atr.value
        dataframe["short_structure_stop"] = local_high + dataframe["atr"] * self.stop_buffer_atr.value
        dataframe["long_risk"] = dataframe["close"] - dataframe["long_structure_stop"]
        dataframe["short_risk"] = dataframe["short_structure_stop"] - dataframe["close"]

        dataframe["long_pullback"] = (
            (dataframe["low"] <= dataframe["ema_21"] * 1.006) &
            (dataframe["close"] > dataframe["open"])
        ).astype("int")
        dataframe["short_pullback"] = (
            (dataframe["high"] >= dataframe["ema_21"] * 0.994) &
            (dataframe["close"] < dataframe["open"])
        ).astype("int")
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        if metadata.get("pair") not in self.allowed_pairs:
            return dataframe

        dataframe.loc[
            (
                (dataframe["daily_change"] > self.min_daily_gain.value) &
                (dataframe["volume_ratio_fast"] > self.min_volume_spike.value) &
                (dataframe["volume_ratio_daily"] > self.min_volume_accel.value) &
                (dataframe["ema_9"] > dataframe["ema_21"]) &
                (dataframe["ema_21"] > dataframe["ema_55"]) &
                (dataframe["close"] > dataframe["ema_55"]) &
                (dataframe["long_pullback"] == 1) &
                (dataframe["rsi"] > 50) &
                (dataframe["rsi"] < 72) &
                (dataframe["adx"] > self.min_adx.value) &
                (dataframe["long_risk"] > 0) &
                (dataframe["long_risk"] < dataframe["close"] * self.max_risk_pct.value) &
                (dataframe["volume"] > 0)
            ),
            ["enter_long", "enter_tag"]
        ] = (1, "daily_gainer_volume_pullback")

        dataframe.loc[
            (
                (dataframe["daily_change"] < -self.min_daily_loss.value) &
                (dataframe["volume_ratio_fast"] > self.min_volume_spike.value) &
                (dataframe["volume_ratio_daily"] > self.min_volume_accel.value) &
                (dataframe["ema_9"] < dataframe["ema_21"]) &
                (dataframe["ema_21"] < dataframe["ema_55"]) &
                (dataframe["close"] < dataframe["ema_55"]) &
                (dataframe["short_pullback"] == 1) &
                (dataframe["rsi"] < 50) &
                (dataframe["rsi"] > 28) &
                (dataframe["adx"] > self.min_adx.value) &
                (dataframe["short_risk"] > 0) &
                (dataframe["short_risk"] < dataframe["close"] * self.max_risk_pct.value) &
                (dataframe["volume"] > 0)
            ),
            ["enter_short", "enter_tag"]
        ] = (1, "daily_loser_volume_pullback")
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
        held_hours = (current_time - trade.open_date_utc).total_seconds() / 3600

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
            if held_hours >= 24:
                return "time_exit_24h"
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
        if held_hours >= 24:
            return "time_exit_24h"
        return None
