#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
BASE_CONFIG = BASE_DIR / "config_widev2_live.json"
GENERATED_CONFIG = BASE_DIR / "config_widev2_live.generated.json"
STATE_FILE = BASE_DIR / "live_top3_pairs_state.json"
COMPOSE_FILE = BASE_DIR.parent / "docker-compose.yml"
BINANCE_FAPI = "https://fapi.binance.com"
MIN_QUOTE_VOLUME = 1_000_000.0
TOP_N = 3


def fetch_json(path, params=None):
    query = f"?{urllib.parse.urlencode(params)}" if params else ""
    request = urllib.request.Request(
        f"{BINANCE_FAPI}{path}{query}",
        headers={"User-Agent": "freqtrade-live-top3-updater/1.0"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def atomic_write_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def symbol_to_pair(symbol):
    if not symbol.endswith("USDT"):
        raise ValueError(f"Unsupported symbol: {symbol}")
    base = symbol[:-4]
    return f"{base}/USDT:USDT"


def load_json(path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text())


def load_blacklist(config):
    exchange = config.get("exchange", {})
    return set(exchange.get("pair_blacklist") or [])


def fetch_active_usdt_perpetual_symbols():
    exchange_info = fetch_json("/fapi/v1/exchangeInfo")
    symbols = set()
    for market in exchange_info.get("symbols", []):
        if (
            market.get("status") == "TRADING"
            and market.get("contractType") == "PERPETUAL"
            and market.get("quoteAsset") == "USDT"
        ):
            symbols.add(market["symbol"])
    return symbols


def fetch_today_open(symbol):
    now = datetime.now(timezone.utc)
    day_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    klines = fetch_json(
        "/fapi/v1/klines",
        {
            "symbol": symbol,
            "interval": "1d",
            "startTime": int(day_start.timestamp() * 1000),
            "limit": 1,
        },
    )
    if not klines:
        return None
    return float(klines[0][1])


def compute_top3(config):
    active_symbols = fetch_active_usdt_perpetual_symbols()
    tickers = fetch_json("/fapi/v1/ticker/24hr")
    blacklist = load_blacklist(config)
    ranked = []

    for ticker in tickers:
        symbol = ticker.get("symbol")
        if symbol not in active_symbols:
            continue

        pair = symbol_to_pair(symbol)
        if pair in blacklist:
            continue

        quote_volume = float(ticker.get("quoteVolume") or 0.0)
        if quote_volume < MIN_QUOTE_VOLUME:
            continue

        last_price = float(ticker.get("lastPrice") or 0.0)
        day_open = fetch_today_open(symbol)
        if not day_open or day_open <= 0 or last_price <= 0:
            continue

        gain = last_price / day_open - 1
        ranked.append(
            {
                "symbol": symbol,
                "pair": pair,
                "gain": gain,
                "last_price": last_price,
                "day_open": day_open,
                "quote_volume": quote_volume,
            }
        )

    ranked.sort(key=lambda item: (item["gain"], item["quote_volume"]), reverse=True)
    top = ranked[:TOP_N]
    if len(top) < TOP_N:
        raise RuntimeError(f"Only found {len(top)} eligible pairs")
    return top


def build_state(top):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    pairs = [item["pair"] for item in top]
    return {
        "updated_at": now.isoformat().replace("+00:00", "Z"),
        "date": now.strftime("%Y-%m-%d"),
        "pairs": pairs,
        "top_change": top[0]["gain"],
        "third_change": top[-1]["gain"],
        "rankings": top,
    }


def build_generated_config(config, pairs):
    generated = deepcopy(config)
    generated.setdefault("exchange", {})["pair_whitelist"] = pairs
    generated["pairlists"] = [{"method": "StaticPairList"}]
    return generated


def get_open_trade_pairs():
    if not GENERATED_CONFIG.exists():
        return set()

    command = [
        "docker",
        "compose",
        "-f",
        str(COMPOSE_FILE),
        "run",
        "--rm",
        "freqtrade",
        "list-trades",
        "--config",
        "/freqtrade/user_data/config_widev2_live.generated.json",
        "--print-json",
    ]
    result = subprocess.run(command, cwd=BASE_DIR.parent, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError("Could not verify open trades; refusing safe restart")

    try:
        trades = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Could not parse open trades; refusing safe restart") from exc

    pairs = set()
    for trade in trades if isinstance(trades, list) else []:
        if trade.get("is_open") and trade.get("pair"):
            pairs.add(trade["pair"])
    return pairs


def restart_bot():
    env = {"FT_CONFIG": "/freqtrade/user_data/config_widev2_live.generated.json"}
    down = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "down"],
        cwd=BASE_DIR.parent,
        capture_output=True,
        text=True,
    )
    if down.returncode != 0:
        raise RuntimeError("docker compose down failed")

    up = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "up", "-d"],
        cwd=BASE_DIR.parent,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
    )
    if up.returncode != 0:
        raise RuntimeError("docker compose up failed")


def main():
    parser = argparse.ArgumentParser(description="Update Freqtrade live config to current Binance USDT-M top3 gainers.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--write-only", action="store_true")
    group.add_argument("--restart", action="store_true")
    group.add_argument("--force-restart", action="store_true")
    args = parser.parse_args()

    config = load_json(BASE_CONFIG)
    if not config:
        raise RuntimeError(f"Missing base config: {BASE_CONFIG}")

    previous_state = load_json(STATE_FILE, {}) or {}
    previous_pairs = previous_state.get("pairs") or []
    top = compute_top3(config)
    state = build_state(top)
    pairs = state["pairs"]
    generated = build_generated_config(config, pairs)

    print("live_top3_pairs:", ", ".join(pairs))
    print("previous_pairs:", ", ".join(previous_pairs) if previous_pairs else "none")
    print("top_change:", f"{state['top_change']:.4%}")
    print("third_change:", f"{state['third_change']:.4%}")

    if args.dry_run:
        return 0

    atomic_write_json(STATE_FILE, state)
    atomic_write_json(GENERATED_CONFIG, generated)
    print(f"wrote_state: {STATE_FILE}")
    print(f"wrote_config: {GENERATED_CONFIG}")

    if args.write_only:
        return 0

    if args.force_restart:
        open_trade_pairs = set()
    else:
        open_trade_pairs = get_open_trade_pairs()

    unsafe_pairs = open_trade_pairs - set(pairs)
    if unsafe_pairs:
        print("restart_deferred: open trades outside new top3:", ", ".join(sorted(unsafe_pairs)))
        return 2

    restart_bot()
    print("restart: ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
