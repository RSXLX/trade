# pragma pylint: disable=missing-docstring, invalid-name, pointless-string-statement
# flake8: noqa: F401

from freqtrade.strategy import IStrategy, IntParameter, DecimalParameter
from pandas import DataFrame
import talib.abstract as ta
import freqtrade.vendor.qtpylib.indicators as qtpylib


class AggressiveScalpPullback(IStrategy):
    """
    Aggressive crypto scalping strategy for Freqtrade.

    Concept:
    - Trade only when short-term trend is bullish.
    - Enter on fast pullbacks inside that trend.
    - Exit quickly on momentum fade, RSI overheated, or short EMA loss.

    Suggested first use:
    - Timeframe: 5m
    - Start with liquid pairs only: BTC/USDT, ETH/USDT, SOL/USDT, BNB/USDT.
    - Always backtest and dry-run before live trading.
    """

    INTERFACE_VERSION = 3

    timeframe = "5m"
    startup_candle_count = 120
    can_short = False

    # Aggressive ROI: tries to take profits quickly.
    minimal_roi = {
        "0": 0.018,
        "10": 0.010,
        "25": 0.005,
        "45": 0
    }

    # Hard stop. Custom stoploss below tightens this dynamically when trade is profitable.
    stoploss = -0.035

    trailing_stop = True
    trailing_stop_positive = 0.006
    trailing_stop_positive_offset = 0.014
    trailing_only_offset_is_reached = True

    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    # Hyperopt-ready parameters. Defaults are intentionally aggressive.
    buy_rsi = IntParameter(25, 45, default=36, space="buy", optimize=True)
    buy_adx = IntParameter(14, 35, default=20, space="buy", optimize=True)
    buy_volume_mult = DecimalParameter(1.0, 2.5, default=1.2, decimals=1, space="buy", optimize=True)

    sell_rsi = IntParameter(62, 82, default=72, space="sell", optimize=True)

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_8"] = ta.EMA(dataframe, timeperiod=8)
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_55"] = ta.EMA(dataframe, timeperiod=55)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["volume_mean_20"] = dataframe["volume"].rolling(20).mean()

        bollinger = qtpylib.bollinger_bands(qtpylib.typical_price(dataframe), window=20, stds=2)
        dataframe["bb_lowerband"] = bollinger["lower"]
        dataframe["bb_middleband"] = bollinger["mid"]
        dataframe["bb_upperband"] = bollinger["upper"]
        dataframe["bb_percent"] = (
            (dataframe["close"] - dataframe["bb_lowerband"]) /
            (dataframe["bb_upperband"] - dataframe["bb_lowerband"])
        )

        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                # Uptrend filter.
                (dataframe["ema_8"] > dataframe["ema_21"]) &
                (dataframe["ema_21"] > dataframe["ema_55"]) &
                (dataframe["close"] > dataframe["ema_55"]) &

                # Pullback entry inside bullish trend.
                (dataframe["rsi"] < self.buy_rsi.value) &
                (dataframe["bb_percent"] < 0.35) &
                (dataframe["close"] < dataframe["ema_21"]) &

                # Momentum/market quality filters.
                (dataframe["adx"] > self.buy_adx.value) &
                (dataframe["volume"] > dataframe["volume_mean_20"] * self.buy_volume_mult.value) &
                (dataframe["volume"] > 0)
            ),
            "enter_long"
        ] = 1

        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (
                    # Fast profit/momentum fade exits.
                    (dataframe["rsi"] > self.sell_rsi.value) |
                    qtpylib.crossed_below(dataframe["ema_8"], dataframe["ema_21"]) |
                    (dataframe["close"] > dataframe["bb_upperband"])
                ) &
                (dataframe["volume"] > 0)
            ),
            "exit_long"
        ] = 1

        return dataframe

    def custom_stoploss(self, pair: str, trade, current_time, current_rate: float,
                        current_profit: float, **kwargs) -> float:
        """
        Tighten risk after profit appears. Values are relative to current price.
        """
        if current_profit > 0.025:
            return -0.006
        if current_profit > 0.015:
            return -0.010
        if current_profit > 0.008:
            return -0.016
        return self.stoploss
