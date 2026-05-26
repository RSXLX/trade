# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This repository is a local Freqtrade research/backtesting workspace for crypto trading strategy experiments. The runtime is Docker Compose with the official `freqtradeorg/freqtrade:stable` image; strategy code is Python using Freqtrade `IStrategy`, pandas DataFrames, TA-Lib, and qtpylib indicators.

The main working tree is `freqtrade_docker_setup/`:

- `docker-compose.yml` starts the default spot dry-run/UI bot using `user_data/config.json` and `AggressiveScalpPullback`.
- `docker-compose.futures-100x.yml` starts a futures dry-run variant using `config_futures_100x_dryrun.json` and `FVG_5R_LeverageSim`.
- `user_data/strategies/` contains the active strategy implementations and many experiment variants.
- `user_data/backtest_reports/` contains local reporting scripts and generated reports.
- `user_data/backtest_results/`, `user_data/data/`, `user_data/logs/`, SQLite files, and `config*.json` are local runtime/private artifacts and are ignored by git.

There is also a root `AggressiveScalpPullback.py` plus `Freqtrade_AggressiveScalpPullback_Guide.md`; the Docker setup uses the copy under `freqtrade_docker_setup/user_data/strategies/`.

## Common Commands

Run these from `freqtrade_docker_setup/` unless noted.

```bash
# Start default dry-run bot and web UI
docker compose up -d

# Stop bot/UI
docker compose down

# Follow logs
docker compose logs -f

# Show running services
docker compose ps
```

Open the UI at `http://127.0.0.1:8080`; credentials come from the active `user_data/config*.json`.

### Data Download

```bash
# Spot 5m data for the default config
docker compose run --rm freqtrade download-data --config /freqtrade/user_data/config.json --timeframes 5m --pairs BTC/USDT ETH/USDT SOL/USDT BNB/USDT XRP/USDT

# Strategies with informative timeframes often need multiple timeframes
docker compose run --rm freqtrade download-data --config /freqtrade/user_data/config.json --timeframes 5m 1h --pairs BTC/USDT ETH/USDT SOL/USDT BNB/USDT XRP/USDT

# Futures data example
docker compose run --rm freqtrade download-data --config /freqtrade/user_data/config_futures_100x_dryrun.json --timeframes 1m 5m 1h --pairs BTC/USDT:USDT ETH/USDT:USDT SOL/USDT:USDT BNB/USDT:USDT XRP/USDT:USDT
```

### Backtesting and Optimization

```bash
# Backtest the default spot strategy
docker compose run --rm freqtrade backtesting --config /freqtrade/user_data/config.json --strategy AggressiveScalpPullback --timeframe 5m

# Backtest any strategy variant and export trades
docker compose run --rm freqtrade backtesting --config /freqtrade/user_data/config.json --strategy <StrategyName> --timeframe 5m --export trades

# Futures backtest example
docker compose run --rm freqtrade backtesting --config /freqtrade/user_data/config_futures_100x_dryrun.json --strategy FVG_5R_LeverageSim --timeframe 5m --export trades

# Hyperopt example from the strategy guide
docker compose run --rm freqtrade hyperopt --config /freqtrade/user_data/config.json --strategy AggressiveScalpPullback --spaces buy sell roi stoploss trailing --timeframe 5m --epochs 200

# Check available timeranges before backtesting
docker compose run --rm freqtrade list-data --config /freqtrade/user_data/config_futures_100x_dryrun.json --show-timerange
```

### Local Python Checks

There is no project-level package manager, test suite, or linter config in this repository. For quick syntax checks on strategy/report scripts, use Python directly from the repo root:

```bash
python3 -m py_compile freqtrade_docker_setup/user_data/strategies/<StrategyFile>.py
python3 -m py_compile AggressiveScalpPullback.py
```

## Strategy Architecture

Freqtrade strategy classes are one class per file under `freqtrade_docker_setup/user_data/strategies/`, normally with the class name matching the file name. Most strategies implement the standard Freqtrade hooks:

- `populate_indicators()` computes indicator columns on the input OHLCV DataFrame.
- `populate_entry_trend()` sets `enter_long` / `enter_short` and optional entry tags.
- `populate_exit_trend()` sets exit signals.
- `custom_stoploss()`, `custom_exit()`, `leverage()`, and related hooks are used by higher-risk futures/price-action variants.
- Strategies using multi-timeframe context import `informative` and require matching historical data for all referenced timeframes.

Major strategy families in this workspace:

- `AggressiveScalp*`: 5m spot scalping using EMA/RSI/ADX/Bollinger logic, with FVG-filtered variants.
- `FVG_*` and `MTF_FVG_*`: fair-value-gap, BOS/sweep, VWAP/order-block, and multi-timeframe price-action experiments; some futures variants simulate high leverage and 5R targets.
- `DailyMovers*`, `DailyTop3Gainer*`, and `WideV2*`: daily mover/top-gainer, wide pullback, peak-lock, time/pair/profile/funding, and profit-guard experiments.

When changing strategy logic, validate with backtests across relevant market regimes and compare more than total return: max drawdown, trade count, win rate, profit factor/expectancy, average trade, consecutive losses, pair-level results, exit reasons, and fee/slippage sensitivity.

## Generated Artifacts and Secrets

`freqtrade_docker_setup/user_data/config*.json` may contain exchange keys, API tokens, and UI passwords. Do not print or commit secrets. Prefer creating or updating `config*.example.json` if shareable configuration is needed.

The `.gitignore` intentionally excludes local Freqtrade runtime outputs: downloaded market data, backtest result zips/JSON, reports, logs, SQLite databases, assistant state, and local secret/env files. Avoid committing generated artifacts unless the user explicitly asks for a report artifact to be versioned.

## Documentation Pointers

- `freqtrade_docker_setup/README.md` documents the minimal Docker UI/dry-run workflow.
- `Freqtrade_AggressiveScalpPullback_Guide.md` explains the original aggressive 5m pullback strategy and risk expectations.
- `freqtrade_docker_setup/FVG_Strategy_Guide.md` explains the FVG strategy variants and their data requirements.
- `freqtrade_docker_setup/Backtest_5R_Optimization_Commands.md` contains example 100x/5R futures backtest commands and interpretation notes.
