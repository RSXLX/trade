# FVG 100x 杠杆 + 5R 模拟方案

我新增了一个只建议用于 dry-run/backtest 的策略：`FVG_5R_LeverageSim`。它使用 futures 模式、isolated margin、策略内 `leverage()` 返回 100x，并用结构止损计算 5R 目标。

## 文件

策略文件：`user_data/strategies/FVG_5R_LeverageSim.py`

模拟配置：`user_data/config_futures_100x_dryrun.json`

专用 Docker Compose：`docker-compose.futures-100x.yml`

## 逻辑

策略用 1h 判断趋势，用 5m 寻找 liquidity sweep、BOS 和 bullish FVG。入场后，用 active FVG 下沿和近期 swing low 的较低值，加一个 ATR buffer，作为结构止损估计。5R 目标等于：

```text
target = entry + (entry - structure_stop) * 5
```

达到目标后通过 `custom_exit` 退出，退出标签为 `take_profit_5r`。如果价格跌破结构止损，则通过 `structure_stop` 退出。

## 非常重要的风险说明

100x 杠杆非常危险。价格反向波动约 1% 就可能导致接近或触发强平，实际强平还会受到维持保证金、资金费率、手续费、滑点和交易所规则影响。这个方案默认 `dry_run: true`，请不要直接改成实盘。即便是模拟，我也把 `max_open_trades` 设为 1、`stake_amount` 设为 25、`tradable_balance_ratio` 设为 0.25，用来限制模拟风险暴露。

## 下载 futures 数据

Binance futures 交易对格式通常是 `BTC/USDT:USDT`。先下载 5m 和 1h 数据：

```bash
cd /Users/sxlx/Documents/trade/freqtrade_docker_setup

docker-compose run --rm freqtrade download-data --config /freqtrade/user_data/config_futures_100x_dryrun.json --timeframes 5m 1h --pairs BTC/USDT:USDT ETH/USDT:USDT SOL/USDT:USDT BNB/USDT:USDT XRP/USDT:USDT
```

## 回测

```bash
docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config_futures_100x_dryrun.json --strategy FVG_5R_LeverageSim --timeframe 5m
```

## 启动 100x dry-run + UI

不要用原来的 `docker-compose.yml`，用专门的 futures compose 文件：

```bash
cd /Users/sxlx/Documents/trade/freqtrade_docker_setup

docker-compose -f docker-compose.futures-100x.yml up -d
```

打开 UI：

```text
http://127.0.0.1:8080
```

登录：

```text
username: freqtrade
password: CHANGE_THIS_PASSWORD
```

停止：

```bash
docker-compose -f docker-compose.futures-100x.yml down
```

## 如果要回到原来的现货 dry-run

```bash
docker-compose -f docker-compose.futures-100x.yml down
docker-compose up -d
```

## 优化建议

如果回测里交易太少，可以降低 `min_gap_atr`、放宽 `risk_distance < close * 0.012` 的限制，或增加交易对。如果回撤太大，可以把 `stake_amount` 继续降低，把 `reward_r` 从 5 调到 3 或 4 做对比，或者把 `swing_window` 调大，让结构止损更保守。
