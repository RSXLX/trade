# Freqtrade 高频激进策略：AggressiveScalpPullback

这是一个用于 Freqtrade 的 5 分钟级别加密货币多头策略。它的核心思路是在短周期多头趋势中等待快速回调，然后尝试吃反弹。策略偏激进，交易频率和回撤风险都可能较高，必须先回测和 dry-run，不建议直接实盘。

## 文件

策略文件：`AggressiveScalpPullback.py`

把这个文件复制到你的 Freqtrade 策略目录：

```bash
user_data/strategies/AggressiveScalpPullback.py
```

## 策略逻辑

策略运行在 `5m` 周期，只做多，不做空。它使用 EMA 8、EMA 21、EMA 55 判断短线多头趋势；使用 RSI 和布林带位置寻找趋势中的回调；使用 ADX 和成交量过滤低质量行情。出场逻辑包括 RSI 过热、EMA 8 下穿 EMA 21、价格冲到布林带上轨、ROI、移动止盈和动态止损。

## 建议交易对

先只用高流动性交易对，例如：

```text
BTC/USDT
ETH/USDT
SOL/USDT
BNB/USDT
XRP/USDT
```

不要一开始用小币种。高频激进策略在小币种上很容易被滑点、插针和流动性伤害。

## 推荐配置重点

在 `config.json` 里，建议先用 dry-run：

```json
"dry_run": true,
"timeframe": "5m",
"max_open_trades": 3,
"stake_currency": "USDT",
"stake_amount": "unlimited",
"tradable_balance_ratio": 0.95
```

如果你用 Binance 现货，先确认交易对命名、手续费和最小下单金额。实盘前最好开启 Telegram 或其他通知。

## 下载数据

示例：下载 Binance 现货 5m 数据。

```bash
freqtrade download-data --exchange binance --timeframes 5m --pairs BTC/USDT ETH/USDT SOL/USDT BNB/USDT XRP/USDT
```

## 回测

```bash
freqtrade backtesting --strategy AggressiveScalpPullback --timeframe 5m
```

建议至少测试牛市、熊市和震荡市三个区间。不要只看总收益，还要看最大回撤、单笔平均收益、胜率、交易次数、连续亏损次数和手续费影响。

## 参数优化

这个策略内置了一些可 hyperopt 的参数，例如入场 RSI、ADX、成交量倍数和出场 RSI。可以先跑：

```bash
freqtrade hyperopt --strategy AggressiveScalpPullback --spaces buy sell roi stoploss trailing --timeframe 5m --epochs 200
```

不要过度优化。高频策略很容易在历史数据上看起来很好，但实盘失效。建议用一段时间训练参数，再用另一段时间做 out-of-sample 验证。

## Dry-run

回测结果可接受后，再运行 dry-run：

```bash
freqtrade trade --strategy AggressiveScalpPullback --dry-run
```

至少观察几天到两周，重点看真实信号是否符合预期、交易频率是否过高、滑点是否明显、退出是否太早或太晚。

## 风控建议

这个策略偏激进，建议实盘前降低风险。可以把 `max_open_trades` 控制在 2 到 3，把单笔仓位控制在账户权益的 5% 到 15%，不要一开始满仓跑。遇到大行情、交易所维护、API 异常、剧烈插针时，高频策略可能出现连续亏损。

## 判断是否值得继续的标准

如果回测和 dry-run 同时满足这些条件，才值得继续小资金实盘：最大回撤可接受；交易次数足够多但不过度频繁；扣除手续费后仍然有正期望；不同市场阶段表现不只依赖某一段行情；亏损主要来自可理解的行情环境，而不是随机噪音。

## 重要提醒

这不是投资建议，也不是可直接盈利的保证。量化策略必须经过数据清洗、手续费/滑点建模、样本外测试、dry-run 和小资金验证。尤其是 5m 高频/短线策略，历史回测和实盘之间的差距可能很大。
