# 100x 5R FVG 优化回测命令

我无法直接访问你本机正在运行的 Docker daemon，所以需要你在 macOS 终端里跑下面命令，然后把结果贴回来。我已经新增两个优化变体：`FVG_5R_LeverageSim_V2` 和 `FVG_5R_LeverageSim_V3_Relaxed`。它们都保留 100x 杠杆模拟、结构止损和 5R 止盈。

## 先确认数据

```bash
cd /Users/sxlx/Documents/trade/freqtrade_docker_setup

docker-compose run --rm freqtrade list-data --config /freqtrade/user_data/config_futures_100x_dryrun.json --show-timerange
```

如果数据不完整，重新下载：

```bash
docker-compose run --rm freqtrade download-data --config /freqtrade/user_data/config_futures_100x_dryrun.json --timeframes 5m 1h --pairs BTC/USDT:USDT ETH/USDT:USDT SOL/USDT:USDT BNB/USDT:USDT XRP/USDT:USDT
```

## 回测原版 V1

```bash
docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config_futures_100x_dryrun.json --strategy FVG_5R_LeverageSim --timeframe 5m
```

## 回测优化版 V2

V2 支持多空，仍要求 sweep + BOS + FVG，但比 V1 更适合 futures。

```bash
docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config_futures_100x_dryrun.json --strategy FVG_5R_LeverageSim_V2 --timeframe 5m
```

## 回测放宽版 V3

V3 支持多空，允许 sweep 或 BOS 任一确认，信号更多。如果 V1/V2 交易太少，优先看 V3。

```bash
docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config_futures_100x_dryrun.json --strategy FVG_5R_LeverageSim_V3_Relaxed --timeframe 5m
```

## 建议把结果导出

如果你的 Freqtrade 版本支持导出，用：

```bash
docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config_futures_100x_dryrun.json --strategy FVG_5R_LeverageSim_V3_Relaxed --timeframe 5m --export trades
```

## 你发我什么结果

请把每个策略回测输出里这些部分贴回来：总收益、总交易次数、胜率、最大回撤、每个 pair 的结果、exit reason 表。如果只贴一个，先贴 V3 的结果。

我下一轮会根据结果继续调：如果没交易，就放宽 FVG/趋势/风险距离；如果亏损来自止损太多，就收紧入场确认；如果盈利但回撤大，就降低交易对或加强过滤；如果 5R 目标命中少，就优化结构止损距离，而不是取消 5R。
