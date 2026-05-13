# FVG / 价格行为策略说明

我给当前 Freqtrade Docker 项目新增了两个策略文件：`MTF_FVG_PriceAction.py` 和 `AggressiveScalpFVG.py`。

`MTF_FVG_PriceAction` 是独立的多周期 FVG 价格行为策略。它用 1h 判断大级别多头结构，用 5m 寻找 bullish Fair Value Gap，并等待价格回补/拒绝 FVG 区域后做多。这个版本信号更少，更接近价格行为交易逻辑。

`AggressiveScalpFVG` 是原先高频回调策略的 FVG 过滤版。它保留 EMA、RSI、ADX、布林带等短线条件，但额外要求 1h 多头结构和 5m bullish FVG 回踩确认。这个版本比原策略更严格，理论上会减少噪音交易。

## 下载 1h 和 5m 数据

因为这两个策略都用了 1h informative timeframe，所以回测前需要同时下载 5m 和 1h 数据：

```bash
cd /Users/sxlx/Documents/trade/freqtrade_docker_setup

docker-compose run --rm freqtrade download-data --config /freqtrade/user_data/config.json --timeframes 5m 1h --pairs BTC/USDT ETH/USDT SOL/USDT BNB/USDT XRP/USDT
```

## 回测独立 FVG 策略

```bash
docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config.json --strategy MTF_FVG_PriceAction --timeframe 5m
```

## 回测 FVG 过滤版高频策略

```bash
docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config.json --strategy AggressiveScalpFVG --timeframe 5m
```

## 在 UI / Dry-run 中切换策略

当前 `docker-compose.yml` 默认启动的是：

```text
AggressiveScalpPullback
```

如果要改成独立 FVG 策略，把 `docker-compose.yml` 里的策略名改成：

```text
MTF_FVG_PriceAction
```

如果要改成 FVG 过滤版高频策略，把策略名改成：

```text
AggressiveScalpFVG
```

改完后重启：

```bash
docker-compose down
docker-compose up -d
```

## FVG 逻辑定义

这里使用的是三根 K 线 bullish FVG 定义：当前 K 线的 low 高于两根 K 线前的 high，中间留下未完全成交的价格不平衡区域。策略记录最近的有效 FVG 区间，然后等待价格回踩这个区域并出现收盘拒绝，再结合 1h 趋势结构做多。

## 注意事项

FVG 和价格行为策略很容易因为定义不同而结果差异很大。这个版本是可回测的工程化定义，不等同于人工主观画图。建议你先分别回测两个策略，再比较交易次数、最大回撤、平均收益、胜率和不同市场阶段表现。如果信号太少，可以降低 `min_gap_atr` 或增加 `fvg_lookback`；如果信号太多，可以提高 `min_gap_atr` 或加强 1h 趋势过滤。
