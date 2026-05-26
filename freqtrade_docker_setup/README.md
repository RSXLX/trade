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

## 8. WideV2 三策略 UI 选择器

这套 Docker UI 现在默认用于 WideV2 dry-run。先创建本地私有配置：

```bash
cp user_data/config_widev2_dryrun.example.json user_data/config_widev2_dryrun.json
```

然后打开 `user_data/config_widev2_dryrun.json`，至少修改 UI 登录字段：

```json
"jwt_secret_key": "CHANGE_ME_LONG_RANDOM_JWT_SECRET",
"ws_token": "CHANGE_ME_LONG_RANDOM_WS_TOKEN",
"password": "CHANGE_ME_PASSWORD"
```

默认配置仍然是：

```json
"dry_run": true
```

选择一个策略启动官方 Freqtrade UI：

```bash
./run-widev2-ui.sh funding
./run-widev2-ui.sh entry-quality-v2
./run-widev2-ui.sh timepair-profile
```

对应策略分别是：

- `funding` → `WideV2OptPeakLockConfirm360d_TimePairFunding`
- `entry-quality-v2` → `WideV2OptPeakLockConfirm360d_EntryQualityV2`
- `timepair-profile` → `WideV2OptPeakLockConfirm360d_TimePairProfile`

也可以不用脚本，直接通过环境变量启动：

```bash
FT_STRATEGY=WideV2OptPeakLockConfirm360d_TimePairFunding docker compose up -d
FT_STRATEGY=WideV2OptPeakLockConfirm360d_EntryQualityV2 docker compose up -d
FT_STRATEGY=WideV2OptPeakLockConfirm360d_TimePairProfile docker compose up -d
```

打开 UI：

```text
http://127.0.0.1:8080
```

端口只绑定在 `127.0.0.1`，不要改成公网可访问地址。

### WideV2 回测

这些策略是 `1m` futures 策略。先检查本地数据范围：

```bash
docker compose run --rm freqtrade list-data --config /freqtrade/user_data/config_widev2_dryrun.json --show-timerange
```

分别回测三个策略：

```bash
docker compose run --rm freqtrade backtesting --config /freqtrade/user_data/config_widev2_dryrun.json --strategy WideV2OptPeakLockConfirm360d_TimePairFunding --timeframe 1m --export trades

docker compose run --rm freqtrade backtesting --config /freqtrade/user_data/config_widev2_dryrun.json --strategy WideV2OptPeakLockConfirm360d_EntryQualityV2 --timeframe 1m --export trades

docker compose run --rm freqtrade backtesting --config /freqtrade/user_data/config_widev2_dryrun.json --strategy WideV2OptPeakLockConfirm360d_TimePairProfile --timeframe 1m --export trades
```

不要只看总收益，还要看最大回撤、交易次数、胜率、profit factor、平均每笔收益、连续亏损、交易对表现和退出原因。

### 小资金实盘前检查

不要直接把 `dry_run` 改成 `false`。至少先完成：

- 三个策略都完成最新数据回测。
- dry-run 跑过多个市场时段，UI 中确认策略名、持仓、成交和日志正常。
- Binance API key 只开交易权限，不开提现权限。
- 确认 isolated margin、`max_open_trades` 和 `stake_amount` 都符合你能承受的风险。
- 修改 UI 密码、JWT secret、ws token，避免使用示例值。
- 确认知道如何执行 `docker compose down` 紧急停止。

## 9. 中文化范围说明

本仓库已经把本地可控部分尽量做成中文，包括运行说明、策略选择器提示、示例配置说明和本地脚本提示。

需要注意：官方 Freqtrade Web UI 来自 Docker 镜像 `freqtradeorg/freqtrade:stable`，本仓库没有包含官方 UI 的前端源码、构建脚本或语言包。因此，不能只通过修改本仓库文件把官方 UI 全量汉化。

如果后续必须让官方 UI 每个页面都显示中文，需要单独做以下其中一种方案：

- fork Freqtrade/FreqUI 前端并添加中文语言包；
- 构建自定义 Freqtrade Docker 镜像并替换 UI 静态资源；
- 等待官方 UI 支持中文 i18n 后再升级镜像。

## 10. GitHub 提交安全边界

可以提交：

- `*.example.json` 示例配置；
- `README.md` 和其它说明文档；
- 启动脚本、辅助脚本；
- 策略源码；
- 不含密钥的本地看板文件。

不要提交：

- 真实 `config*.json`；
- 交易所 API key、secret；
- UI 密码、JWT secret、ws token；
- SQLite 数据库；
- 日志、下载行情数据、回测结果压缩包；
- 任何包含账户、密钥或私密运行状态的文件。

## 11. 常见问题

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
