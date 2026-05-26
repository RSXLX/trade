from datetime import datetime

import numpy as np
import talib.abstract as ta
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy
from pandas import DataFrame


class ProfitableTradePattern_5m_Futures(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "5m"
    startup_candle_count = 288
    can_short = True

    minimal_roi = {"0": 10.0}
    stoploss = -0.30
    trailing_stop = False
    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    leverage_value = 20.0

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["rsi_14"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["atr_14"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr_14"] / dataframe["close"] * 100

        dataframe["vol_mean_20"] = dataframe["volume"].rolling(20).mean()
        dataframe["vol_ratio20"] = dataframe["volume"] / dataframe["vol_mean_20"]

        bb_mid = dataframe["close"].rolling(20).mean()
        bb_std = dataframe["close"].rolling(20).std()
        dataframe["bb_mid"] = bb_mid
        dataframe["bb_upper"] = bb_mid + 2 * bb_std
        dataframe["bb_lower"] = bb_mid - 2 * bb_std
        bb_width = dataframe["bb_upper"] - dataframe["bb_lower"]
        dataframe["bb_pos"] = np.where(
            bb_width > 0,
            (dataframe["close"] - dataframe["bb_lower"]) / bb_width,
            np.nan,
        )

        dataframe["ret_60m"] = dataframe["close"] / dataframe["close"].shift(12) - 1
        dataframe["ret_4h"] = dataframe["close"] / dataframe["close"].shift(48) - 1
        dataframe["dist_ema21_pct"] = (dataframe["close"] / dataframe["ema_21"] - 1) * 100

        dataframe["trend_aligned_long"] = (
            (dataframe["close"] > dataframe["ema_21"]) &
            (dataframe["ema_21"] > dataframe["ema_55"])
        )
        dataframe["trend_aligned_short"] = (
            (dataframe["close"] < dataframe["ema_21"]) &
            (dataframe["ema_21"] < dataframe["ema_55"])
        )

        dataframe["green_candle"] = dataframe["close"] > dataframe["open"]
        dataframe["red_candle"] = dataframe["close"] < dataframe["open"]
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        r1_long = (
            (dataframe["trend_aligned_long"]) &
            (dataframe["ret_60m"] > 0) &
            (dataframe["vol_ratio20"] >= 1.0) &
            (dataframe["rsi_14"] >= 50) &
            (dataframe["rsi_14"] <= 75) &
            (dataframe["atr_pct"] >= 0.5) &
            (dataframe["atr_pct"] <= 3.5) &
            (dataframe["bb_pos"] >= 0.55) &
            (dataframe["bb_pos"] <= 1.15) &
            (dataframe["volume"] > 0)
        )
        dataframe.loc[r1_long, ["enter_long", "enter_tag"]] = (
            1,
            "r1_long_momentum_trend_volume",
        )

        no_signal = dataframe["enter_long"].isna() & dataframe["enter_short"].isna()

        r2_long = (
            (dataframe["trend_aligned_long"]) &
            (dataframe["ret_4h"] > 0.01) &
            (dataframe["dist_ema21_pct"] >= -0.5) &
            (dataframe["dist_ema21_pct"] <= 2.5) &
            (dataframe["rsi_14"] >= 45) &
            (dataframe["rsi_14"] <= 70) &
            (dataframe["atr_pct"] >= 0.4) &
            (dataframe["atr_pct"] <= 3.0) &
            (dataframe["volume"] > 0)
        )
        dataframe.loc[r2_long & no_signal, ["enter_long", "enter_tag"]] = (
            1,
            "r2_long_trend_pullback_continuation",
        )
        no_signal = dataframe["enter_long"].isna() & dataframe["enter_short"].isna()

        r3_short = (
            (dataframe["rsi_14"] >= 35) &
            (dataframe["rsi_14"] <= 60) &
            (dataframe["dist_ema21_pct"] >= -1.0) &
            (dataframe["dist_ema21_pct"] <= 1.0) &
            (dataframe["atr_pct"] >= 0.3) &
            (dataframe["atr_pct"] <= 1.8) &
            (dataframe["vol_ratio20"] <= 1.3) &
            (dataframe["ret_60m"] <= 0.003) &
            (dataframe["bb_pos"] < 0.85) &
            (dataframe["volume"] > 0)
        )
        dataframe.loc[r3_short & no_signal, ["enter_short", "enter_tag"]] = (
            1,
            "r3_short_weak_reversion",
        )
        no_signal = dataframe["enter_long"].isna() & dataframe["enter_short"].isna()

        r4_long = (
            (dataframe["atr_pct"] >= 0.7) &
            (dataframe["vol_ratio20"] >= 1.2) &
            (dataframe["ret_60m"] > 0.005) &
            (dataframe["rsi_14"] >= 50) &
            (dataframe["rsi_14"] <= 78) &
            (dataframe["close"] > dataframe["ema_21"]) &
            (dataframe["volume"] > 0)
        )
        dataframe.loc[r4_long & no_signal, ["enter_long", "enter_tag"]] = (
            1,
            "r4_fast_vol_news_long",
        )
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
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

        current = dataframe.iloc[-1]
        tag = getattr(trade, "enter_tag", "") or ""
        held_minutes = (current_time - trade.open_date_utc).total_seconds() / 60
        is_short = bool(getattr(trade, "is_short", False))

        if tag == "r4_fast_vol_news_long":
            return self._exit_r4_fast_vol_news_long(current, current_profit, held_minutes)

        if tag == "r3_short_weak_reversion" or is_short:
            return self._exit_r3_short_weak_reversion(current, current_rate, current_profit, held_minutes)

        if tag == "r2_long_trend_pullback_continuation":
            return self._exit_r2_long_trend_pullback_continuation(
                current,
                current_rate,
                current_profit,
                held_minutes,
            )

        if tag == "r1_long_momentum_trend_volume":
            return self._exit_r1_long_momentum_trend_volume(
                current,
                current_rate,
                current_profit,
                held_minutes,
            )

        return None

    def _exit_r4_fast_vol_news_long(
        self,
        current,
        current_profit: float,
        held_minutes: float,
    ) -> str | None:
        if current_profit >= 0.008:
            return "r4_take_profit"
        if current_profit <= -0.006:
            return "r4_stop_loss"
        if held_minutes >= 30:
            return "r4_time_exit_30m"
        if bool(current.get("red_candle", False)) and current_profit <= 0:
            return "r4_momentum_reversal"
        return None

    def _exit_r3_short_weak_reversion(
        self,
        current,
        current_rate: float,
        current_profit: float,
        held_minutes: float,
    ) -> str | None:
        if current_profit >= 0.006:
            return "r3_take_profit"
        if current_profit <= -0.010:
            return "r3_stop_loss"
        if held_minutes >= 240:
            return "r3_time_exit_4h"
        if current_rate > float(current.get("ema_21", current_rate)) * 1.01:
            return "r3_ema21_break"
        if float(current.get("rsi_14", 0) or 0) > 65:
            return "r3_rsi_reversal"
        return None

    def _exit_r2_long_trend_pullback_continuation(
        self,
        current,
        current_rate: float,
        current_profit: float,
        held_minutes: float,
    ) -> str | None:
        if current_profit >= 0.010:
            return "r2_take_profit"
        if current_profit <= -0.010:
            return "r2_stop_loss"
        if held_minutes >= 720:
            return "r2_time_exit_12h"
        if current_rate < float(current.get("ema_55", current_rate)):
            return "r2_ema55_loss"
        if float(current.get("ret_60m", 0) or 0) < -0.01:
            return "r2_momentum_loss"
        return None

    def _exit_r1_long_momentum_trend_volume(
        self,
        current,
        current_rate: float,
        current_profit: float,
        held_minutes: float,
    ) -> str | None:
        if current_profit >= 0.012:
            return "r1_take_profit"
        if current_profit <= -0.010:
            return "r1_stop_loss"
        if held_minutes >= 360:
            return "r1_time_exit_6h"
        if current_rate < float(current.get("ema_21", current_rate)) and current_profit <= 0:
            return "r1_ema21_loss"
        return None
