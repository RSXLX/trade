# Freqtrade UI Docker 方案

这个目录是一套最小可运行的 Freqtrade Docker 配置，已开启 Freqtrade REST API / Web UI，并内置策略 `AggressiveScalpPullback`。默认是 dry-run，不会真实下单。

## 目录结构

```text
freqtrade_docker_setup/
  docker-compose.yml
  user_data/
    config.json
    strategies/
      AggressiveScalpPullback.py
```

## 1. 修改配置

打开 `user_data/config.json`，至少修改这些字段：

```json
"jwt_secret_key": "CHANGE_THIS_LONG_RANDOM_JWT_SECRET",
"ws_token": "CHANGE_THIS_LONG_RANDOM_WS_TOKEN",
"password": "CHANGE_THIS_PASSWORD"
```

如果只跑 dry-run，Binance API key 可以先不填。准备实盘前再填，并且建议 API key 只开交易权限，不要开提现权限。

## 2. 启动 Freqtrade + UI

在这个目录运行：

```bash
docker compose up -d
```

查看日志：

```bash
docker compose logs -f
```

停止：

```bash
docker compose down
```

## 3. 打开 UI

浏览器打开：

```text
http://127.0.0.1:8080
```

登录用户名和密码来自 `config.json`：

```json
"username": "freqtrade",
"password": "CHANGE_THIS_PASSWORD"
```

## 4. 下载历史数据用于回测

先下载 5m 数据：

```bash
docker compose run --rm freqtrade download-data --config /freqtrade/user_data/config.json --timeframes 5m --pairs BTC/USDT ETH/USDT SOL/USDT BNB/USDT XRP/USDT
```

## 5. 回测策略

```bash
docker compose run --rm freqtrade backtesting --config /freqtrade/user_data/config.json --strategy AggressiveScalpPullback --timeframe 5m
```

建议先测试不同时间段，比如牛市、熊市、震荡市。不要只看收益率，也要看最大回撤、交易次数、平均收益、连续亏损和手续费影响。

## 6. Dry-run 运行

`docker compose up -d` 默认启动 dry-run 交易，因为 `config.json` 里设置了：

```json
"dry_run": true
```

你可以在 UI 里查看机器人状态、持仓、交易记录和收益情况。

## 7. 实盘前检查

实盘前不要直接把 `dry_run` 改成 `false`。先确认回测和 dry-run 表现稳定，确认交易对流动性足够，确认 Binance API key 没有提现权限，确认仓位大小可接受，确认策略在异常行情下的回撤符合预期。

## 8. 常见问题

如果 UI 打不开，先检查容器是否在运行：

```bash
docker compose ps
```

如果日志里提示配置错误，优先检查 `config.json` 的 JSON 格式、API server 配置、交易对是否被 Binance 支持。

如果端口被占用，可以把 `docker-compose.yml` 里的端口改成：

```yaml
ports:
  - "127.0.0.1:8081:8080"
```

然后用 `http://127.0.0.1:8081` 访问。
