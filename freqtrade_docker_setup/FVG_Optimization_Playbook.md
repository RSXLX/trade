# FVG 策略优化清单与新增策略

这次我在当前 Freqtrade 项目里新增了三个 FVG 优化策略：`FVG_BOS_Sweep`、`FVG_VWAP_Trend`、`FVG_OrderBlock_Momentum`。它们都保留多周期确认，用 1h 判断大方向，用 5m 找入场。

## 优化思路清单

FVG 本身只是价格不平衡区域，单独使用很容易出现假信号。更实用的优化方向包括：加入 1h 趋势过滤，避免逆大势做 FVG；加入 liquidity sweep，要求价格先扫掉短期低点再收回，减少盲目接刀；加入 BOS，也就是短期结构向上突破，确认扫流动性后买盘接管；加入 VWAP，避免在弱势均价下方做多；加入成交量过滤，要求 FVG 形成时伴随放量；加入 ATR 过滤，排除过小的无意义 FVG；加入 order block 近似区域，要求 FVG 和前一根 impulse 前的价格区域有重叠；加入动态止损和移动止盈，避免短线利润回吐。

## 新增策略 1：FVG_BOS_Sweep

这个策略更接近 SMC/ICT 的交易逻辑：先扫短期低点，随后向上突破短期结构，再形成 bullish FVG，最后等待价格回踩 FVG 后做多。它的信号会比普通 FVG 少，但质量理论上更高。适合优先回测 BTC、ETH、SOL 这类流动性较好的交易对。

回测命令：

```bash
cd /Users/sxlx/Documents/trade/freqtrade_docker_setup

docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config.json --strategy FVG_BOS_Sweep --timeframe 5m
```

## 新增策略 2：FVG_VWAP_Trend

这个策略更偏趋势延续。它要求 1h 多头，5m EMA 多头，价格在 rolling VWAP 上方，并且回踩 FVG 后仍站在 VWAP 上方。它适合强趋势行情，目标是避免在弱势或均价下方乱做多。

回测命令：

```bash
docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config.json --strategy FVG_VWAP_Trend --timeframe 5m
```

## 新增策略 3：FVG_OrderBlock_Momentum

这个策略把强动量 K 线前一根 K 线的范围当作简化 order block，再和 FVG 区间求重叠。只有价格回踩这个重叠区域并出现阳线拒绝时才入场。它更适合捕捉强动量后的第一次回踩。

回测命令：

```bash
docker-compose run --rm freqtrade backtesting --config /freqtrade/user_data/config.json --strategy FVG_OrderBlock_Momentum --timeframe 5m
```

## 先下载数据

这几个策略都需要 5m 和 1h 数据：

```bash
cd /Users/sxlx/Documents/trade/freqtrade_docker_setup

docker-compose run --rm freqtrade download-data --config /freqtrade/user_data/config.json --timeframes 5m 1h --pairs BTC/USDT ETH/USDT SOL/USDT BNB/USDT XRP/USDT
```

## 建议回测顺序

先跑 `FVG_BOS_Sweep`，因为它的逻辑最完整；再跑 `FVG_VWAP_Trend`，看强趋势行情下是否更稳；最后跑 `FVG_OrderBlock_Momentum`，看强动量回踩是否有足够交易次数。和之前的 `MTF_FVG_PriceAction`、`AggressiveScalpFVG` 一起比较。

建议重点看最大回撤、总交易次数、平均单笔收益、连续亏损次数、不同交易对表现是否集中在单一币种、是否只依赖单一行情阶段。如果交易次数太少，优先放宽 `min_gap_atr`、`fvg_lookback` 或成交量倍数；如果交易次数太多或回撤太大，优先提高 `min_gap_atr`、加强 1h 趋势过滤，或缩小交易对范围。

## 切换 UI / dry-run 策略

修改 `docker-compose.yml` 里的策略名，例如：

```yaml
--strategy FVG_BOS_Sweep
```

然后重启：

```bash
docker-compose down
docker-compose up -d
```

## 注意

这些策略是系统化的 FVG/SMC 近似实现，不是主观画图版本。回测表现不代表实盘收益。尤其是 5m 加密策略，手续费、滑点、交易所延迟和行情插针都会明显影响结果。实盘前请至少先跑 dry-run，并确认 Binance API 没有提现权限。
