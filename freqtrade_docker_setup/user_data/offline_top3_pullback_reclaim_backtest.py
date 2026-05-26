import json
from pathlib import Path
import pandas as pd

BASE = Path('/freqtrade/user_data/data/binance/futures')
RANKINGS = Path('/freqtrade/user_data/daily_top3_gainers_360d_with_heat_from_5m.json')
PAIRS_FILE = Path('/freqtrade/user_data/top3_pairs_20260419_20260519.txt')
OUT = Path('/freqtrade/user_data/backtest_results/offline_top3_pullback_reclaim_20260419_20260508.json')
START = pd.Timestamp('2026-04-19', tz='UTC')
END = pd.Timestamp('2026-05-08', tz='UTC')
STAKE = 25.0
LEVERAGE = 7.0
FEE_RATE = 0.0005


def pair_to_file(pair):
    base = pair.replace('/', '_').replace(':', '_')
    return BASE / f'{base}-1m-futures.feather'


def ema(series, span):
    return series.ewm(span=span, adjust=False).mean()


def atr(dataframe, window=14):
    previous_close = dataframe['close'].shift(1)
    true_range = pd.concat(
        [
            (dataframe['high'] - dataframe['low']).abs(),
            (dataframe['high'] - previous_close).abs(),
            (dataframe['low'] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return true_range.rolling(window).mean()


rankings = json.loads(RANKINGS.read_text())
pairs = PAIRS_FILE.read_text().splitlines()
frames = []
for pair in pairs:
    path = pair_to_file(pair)
    if not path.exists():
        continue

    dataframe = pd.read_feather(path)
    dataframe['date'] = pd.to_datetime(dataframe['date'], utc=True)
    dataframe = dataframe[(dataframe['date'] >= START) & (dataframe['date'] < END)].copy()
    if len(dataframe) < 1500:
        continue

    dataframe['pair'] = pair
    dataframe['ema_9'] = ema(dataframe['close'], 9)
    dataframe['ema_21'] = ema(dataframe['close'], 21)
    dataframe['atr'] = atr(dataframe, 14)
    dataframe['volume_mean_20'] = dataframe['volume'].rolling(20).mean()
    dataframe['volume_mean_1440'] = dataframe['volume'].rolling(1440).mean()
    dataframe['volume_ratio_fast'] = dataframe['volume'] / dataframe['volume_mean_20']
    dataframe['volume_ratio_daily'] = dataframe['volume_mean_20'] / dataframe['volume_mean_1440']

    day_key = dataframe['date'].dt.strftime('%Y-%m-%d')
    day_open = dataframe.groupby(day_key)['open'].transform('first')
    dataframe['intraday_gain'] = dataframe['close'] / day_open - 1

    local_low = dataframe['low'].shift(1).rolling(20).min()
    dataframe['long_structure_stop'] = local_low - dataframe['atr'] * 0.05
    dataframe['long_risk'] = dataframe['close'] - dataframe['long_structure_stop']
    dataframe['long_risk_atr'] = dataframe['long_risk'] / dataframe['atr']
    dataframe['entry_not_overextended'] = dataframe['close'] <= dataframe['ema_21'] * 1.04

    recent_high = dataframe['high'].shift(1).rolling(5).max()
    body = (dataframe['close'] - dataframe['open']).abs()
    candle_range = dataframe['high'] - dataframe['low']
    dataframe['pullback_recent'] = (
        ((dataframe['low'] <= dataframe['ema_21']) | (dataframe['close'] < dataframe['ema_9']))
        .rolling(30)
        .max()
        .fillna(0)
        .astype(bool)
    )
    dataframe['ema_reclaim'] = (
        (dataframe['close'] > dataframe['ema_9'])
        & (dataframe['close'] > dataframe['ema_21'])
        & (dataframe['ema_9'] >= dataframe['ema_21'])
    )
    dataframe['second_strength'] = (
        (dataframe['close'] > dataframe['open'])
        & (dataframe['close'] > recent_high)
        & (body > candle_range * 0.20)
    )

    dataframe['below_ema9_3'] = (dataframe['close'] < dataframe['ema_9']).rolling(3).sum()
    dataframe['recent_low_5'] = dataframe['low'].shift(1).rolling(5).min()
    dataframe['bearish_volume_3'] = (
        (dataframe['close'] < dataframe['open']) & (dataframe['volume_ratio_fast'] > 1.5)
    ).rolling(3).sum()
    dataframe['recovery_failed_3'] = (
        (dataframe['below_ema9_3'] >= 2)
        & (dataframe['close'] < dataframe['recent_low_5'])
        & (dataframe['bearish_volume_3'] >= 1)
    )

    days = dataframe['date'].dt.strftime('%Y-%m-%d')
    dataframe['is_daily_top3_gainer'] = [pair in rankings.get(day, {}).get('pairs', []) for day in days]
    dataframe['daily_third_change'] = [rankings.get(day, {}).get('third_change', 0.0) for day in days]
    dataframe['daily_top_change'] = [rankings.get(day, {}).get('top_change', 0.0) for day in days]
    dataframe['entry_signal'] = (
        dataframe['is_daily_top3_gainer']
        & (dataframe['daily_third_change'] >= 0.10)
        & (dataframe['daily_top_change'] >= 0.20)
        & (dataframe['intraday_gain'] >= 0.08)
        & dataframe['pullback_recent']
        & dataframe['ema_reclaim']
        & dataframe['second_strength']
        & (dataframe['volume_ratio_fast'] > 0.50)
        & (dataframe['volume_ratio_daily'] > 0.50)
        & (dataframe['long_risk'] > 0)
        & (dataframe['long_risk'] < dataframe['close'] * 0.015)
        & (dataframe['long_risk_atr'] <= 4.5)
        & dataframe['entry_not_overextended']
        & (dataframe['volume'] > 0)
    )
    frames.append(dataframe)

if not frames:
    raise SystemExit('no data frames')

all_data = pd.concat(frames).sort_values(['date', 'pair']).reset_index(drop=True)
by_pair = {pair: group.reset_index(drop=True) for pair, group in all_data.groupby('pair')}
events = []
for pair, group in by_pair.items():
    for _, row in group[group['entry_signal']].iterrows():
        events.append((row['date'], pair))
events.sort()

trades = []
open_until = None
for timestamp, pair in events:
    if open_until is not None and timestamp <= open_until:
        continue

    dataframe = by_pair[pair]
    index_matches = dataframe.index[dataframe['date'] == timestamp]
    if len(index_matches) == 0:
        continue

    entry_index = int(index_matches[0])
    entry = dataframe.iloc[entry_index]
    entry_rate = float(entry['close'])
    structure_stop = float(entry['long_structure_stop'] or 0)
    max_rate = entry_rate
    exit_reason = 'max_hold_3h'
    exit_index = min(entry_index + 180, len(dataframe) - 1)
    exit_rate = float(dataframe.iloc[exit_index]['close'])
    exit_time = dataframe.iloc[exit_index]['date']

    for row_index in range(entry_index + 1, min(entry_index + 180, len(dataframe))):
        row = dataframe.iloc[row_index]
        rate = float(row['close'])
        max_rate = max(max_rate, float(row['high']))
        current_profit = (rate / entry_rate - 1) * LEVERAGE
        peak_profit = (max_rate / entry_rate - 1) * LEVERAGE
        peak_drawdown = 1 - rate / max_rate if max_rate > 0 else 0

        if current_profit <= -0.30:
            exit_reason = 'hard_stop_30pct'
            exit_rate = rate
            exit_time = row['date']
            break
        if structure_stop > 0 and rate <= structure_stop:
            exit_reason = 'structure_stop_long'
            exit_rate = rate
            exit_time = row['date']
            break
        if current_profit * 100 <= -30:
            exit_reason = 'max_loss_30usdt'
            exit_rate = rate
            exit_time = row['date']
            break
        if peak_profit >= 0.30 and current_profit > 0 and peak_drawdown >= 0.08 and bool(row['recovery_failed_3']):
            exit_reason = 'peak_lock_confirm'
            exit_rate = rate
            exit_time = row['date']
            break
        if peak_profit >= 0.50 and (peak_profit - current_profit) >= peak_profit * 0.45:
            exit_reason = 'profit_pullback_60pct'
            exit_rate = rate
            exit_time = row['date']
            break

    profit_ratio = (exit_rate / entry_rate - 1) * LEVERAGE - FEE_RATE * 2 * LEVERAGE
    trades.append(
        {
            'pair': pair,
            'open_date': timestamp.isoformat(),
            'close_date': exit_time.isoformat(),
            'open_rate': entry_rate,
            'close_rate': exit_rate,
            'profit_ratio': profit_ratio,
            'profit_abs': STAKE * profit_ratio,
            'exit_reason': exit_reason,
        }
    )
    open_until = exit_time

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(trades, indent=2, ensure_ascii=False))
print('pairs_with_data', len(frames))
print('signals', len(events))
print('trades', len(trades))
if trades:
    profits = [trade['profit_ratio'] for trade in trades]
    wins = [profit for profit in profits if profit > 0]
    losses = [profit for profit in profits if profit <= 0]
    gross_win = sum(wins)
    gross_loss = -sum(losses)
    print('total_profit_pct', f'{sum(profits) * 100:.2f}')
    print('total_profit_abs', f'{sum(trade["profit_abs"] for trade in trades):.4f}')
    print('winrate', f'{len(wins) / len(trades) * 100:.2f}')
    print('avg_profit_pct', f'{sum(profits) / len(profits) * 100:.2f}')
    print('profit_factor', f'{gross_win / gross_loss:.2f}' if gross_loss else 'inf')
    print('max_loss_pct', f'{min(profits) * 100:.2f}')
    print('max_win_pct', f'{max(profits) * 100:.2f}')

    from collections import Counter

    print('exit_reasons', dict(Counter(trade['exit_reason'] for trade in trades)))
    print('pair_counts', dict(Counter(trade['pair'] for trade in trades)))
    for trade in trades[:30]:
        print(trade['open_date'], trade['pair'], f'{trade["profit_ratio"] * 100:.2f}%', trade['exit_reason'])
