import itertools
import json
from collections import Counter
from pathlib import Path

import pandas as pd

BASE = Path('/freqtrade/user_data/data/binance/futures')
RANKINGS = Path('/freqtrade/user_data/daily_top3_gainers_360d_with_heat_from_5m.json')
PAIRS_FILE = Path('/freqtrade/user_data/top3_pairs_20260419_20260519.txt')
OUT = Path('/freqtrade/user_data/backtest_results/offline_top3_pullback_param_search_20260419_20260508.json')
START = pd.Timestamp('2026-04-19', tz='UTC')
END = pd.Timestamp('2026-05-08', tz='UTC')
STAKE = 25.0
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


def load_frames():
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
        recent_low = dataframe['low'].shift(1).rolling(20).min()
        dataframe['long_structure_stop'] = recent_low - dataframe['atr'] * 0.05
        dataframe['long_risk'] = dataframe['close'] - dataframe['long_structure_stop']
        dataframe['long_risk_atr'] = dataframe['long_risk'] / dataframe['atr']
        dataframe['recent_high_3'] = dataframe['high'].rolling(3).max()
        dataframe['below_ema9_3'] = (dataframe['close'] < dataframe['ema_9']).rolling(3).sum()
        dataframe['recent_low_5'] = dataframe['low'].shift(1).rolling(5).min()
        days = dataframe['date'].dt.strftime('%Y-%m-%d')
        dataframe['is_daily_top3_gainer'] = [pair in rankings.get(day, {}).get('pairs', []) for day in days]
        dataframe['daily_third_change'] = [rankings.get(day, {}).get('third_change', 0.0) for day in days]
        dataframe['daily_top_change'] = [rankings.get(day, {}).get('top_change', 0.0) for day in days]
        frames.append(dataframe)
    return frames


def add_param_indicators(frame, params):
    dataframe = frame.copy()
    recent_high = dataframe['high'].shift(1).rolling(params['continuation_lookback']).max()
    body = (dataframe['close'] - dataframe['open']).abs()
    candle_range = dataframe['high'] - dataframe['low']
    dataframe['pullback_recent'] = (
        ((dataframe['low'] <= dataframe['ema_21']) | (dataframe['close'] < dataframe['ema_9']))
        .rolling(params['pullback_lookback'])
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
    dataframe['entry_not_overextended'] = dataframe['close'] <= dataframe['ema_21'] * (1 + params['max_entry_extension'])
    dataframe['bearish_volume_3'] = (
        (dataframe['close'] < dataframe['open']) & (dataframe['volume_ratio_fast'] > params['peak_lock_volume'])
    ).rolling(3).sum()
    dataframe['recovery_failed_3'] = (
        (dataframe['below_ema9_3'] >= 2)
        & (dataframe['close'] < dataframe['recent_low_5'])
        & (dataframe['bearish_volume_3'] >= 1)
    )
    dataframe['entry_signal'] = (
        dataframe['is_daily_top3_gainer']
        & (dataframe['daily_third_change'] >= params['min_third_change'])
        & (dataframe['daily_top_change'] >= params['min_top_change'])
        & (dataframe['intraday_gain'] >= params['min_intraday_gain'])
        & dataframe['pullback_recent']
        & dataframe['ema_reclaim']
        & dataframe['second_strength']
        & (dataframe['volume_ratio_fast'] > params['min_volume_spike'])
        & (dataframe['volume_ratio_daily'] > params['min_volume_accel'])
        & (dataframe['long_risk'] > 0)
        & (dataframe['long_risk'] < dataframe['close'] * params['max_risk_pct'])
        & (dataframe['long_risk_atr'] <= params['max_risk_atr'])
        & dataframe['entry_not_overextended']
        & (dataframe['volume'] > 0)
    )
    return dataframe


def run_backtest(frames, params):
    prepared = [add_param_indicators(frame, params) for frame in frames]
    by_pair = {frame['pair'].iloc[0]: frame.reset_index(drop=True) for frame in prepared}
    events = []
    for pair, dataframe in by_pair.items():
        for _, row in dataframe[dataframe['entry_signal']].iterrows():
            events.append((row['date'], pair))
    events.sort()
    trades = []
    open_until = None
    for timestamp, pair in events:
        if open_until is not None and timestamp <= open_until:
            continue
        dataframe = by_pair[pair]
        matches = dataframe.index[dataframe['date'] == timestamp]
        if len(matches) == 0:
            continue
        entry_index = int(matches[0])
        entry = dataframe.iloc[entry_index]
        entry_rate = float(entry['close'])
        structure_stop = float(entry['long_structure_stop'] or 0)
        max_rate = entry_rate
        exit_reason = 'max_hold'
        exit_index = min(entry_index + params['max_hold_minutes'], len(dataframe) - 1)
        exit_rate = float(dataframe.iloc[exit_index]['close'])
        exit_time = dataframe.iloc[exit_index]['date']
        for row_index in range(entry_index + 1, min(entry_index + params['max_hold_minutes'], len(dataframe))):
            row = dataframe.iloc[row_index]
            rate = float(row['close'])
            max_rate = max(max_rate, float(row['high']))
            current_profit = (rate / entry_rate - 1) * params['leverage']
            peak_profit = (max_rate / entry_rate - 1) * params['leverage']
            peak_drawdown = 1 - rate / max_rate if max_rate > 0 else 0
            if current_profit <= params['hard_stop_profit']:
                exit_reason = 'hard_stop'
                exit_rate = rate
                exit_time = row['date']
                break
            if structure_stop > 0 and rate <= structure_stop:
                exit_reason = 'structure_stop'
                exit_rate = rate
                exit_time = row['date']
                break
            if peak_profit >= params['peak_lock_min_profit'] and current_profit > 0 and peak_drawdown >= params['peak_lock_drawdown'] and bool(row['recovery_failed_3']):
                exit_reason = 'peak_lock'
                exit_rate = rate
                exit_time = row['date']
                break
            if peak_profit >= params['min_pullback_profit'] and (peak_profit - current_profit) >= peak_profit * params['profit_pullback']:
                exit_reason = 'profit_pullback'
                exit_rate = rate
                exit_time = row['date']
                break
        profit_ratio = (exit_rate / entry_rate - 1) * params['leverage'] - FEE_RATE * 2 * params['leverage']
        trades.append({'pair': pair, 'profit_ratio': profit_ratio, 'exit_reason': exit_reason})
        open_until = exit_time
    profits = [trade['profit_ratio'] for trade in trades]
    wins = [profit for profit in profits if profit > 0]
    losses = [profit for profit in profits if profit <= 0]
    gross_loss = -sum(losses)
    return {
        'params': params,
        'trades': len(trades),
        'total_profit_pct': sum(profits) * 100,
        'winrate': len(wins) / len(trades) * 100 if trades else 0,
        'avg_profit_pct': sum(profits) / len(profits) * 100 if profits else 0,
        'profit_factor': sum(wins) / gross_loss if gross_loss else 999.0,
        'max_loss_pct': min(profits) * 100 if profits else 0,
        'max_win_pct': max(profits) * 100 if profits else 0,
        'exit_reasons': dict(Counter(trade['exit_reason'] for trade in trades)),
    }


frames = load_frames()
base = {
    'min_third_change': 0.10,
    'min_top_change': 0.20,
    'min_intraday_gain': 0.08,
    'min_volume_spike': 0.50,
    'min_volume_accel': 0.50,
    'continuation_lookback': 5,
    'pullback_lookback': 30,
    'max_entry_extension': 0.04,
    'max_risk_atr': 4.5,
    'peak_lock_volume': 1.5,
    'peak_lock_min_profit': 0.30,
    'peak_lock_drawdown': 0.08,
    'min_pullback_profit': 0.50,
    'profit_pullback': 0.45,
    'max_hold_minutes': 180,
}
results = []
for leverage, max_risk_pct, hard_stop_profit, min_volume_spike, max_entry_extension, max_hold_minutes in itertools.product(
    [7.0, 10.0],
    [0.015, 0.020, 0.025],
    [-0.30, -0.45, -0.60],
    [0.40, 0.50, 0.60],
    [0.035, 0.040, 0.050],
    [120, 180],
):
    params = dict(base)
    params.update(
        {
            'leverage': leverage,
            'max_risk_pct': max_risk_pct,
            'hard_stop_profit': hard_stop_profit,
            'min_volume_spike': min_volume_spike,
            'max_entry_extension': max_entry_extension,
            'max_hold_minutes': max_hold_minutes,
        }
    )
    result = run_backtest(frames, params)
    if result['trades'] >= 25:
        results.append(result)

results.sort(key=lambda result: (result['profit_factor'], result['total_profit_pct']), reverse=True)
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(results, indent=2, ensure_ascii=False))
print('frames', len(frames))
print('tested_results', len(results))
for result in results[:20]:
    params = result['params']
    print(
        'trades', result['trades'],
        'total', f"{result['total_profit_pct']:.2f}%",
        'pf', f"{result['profit_factor']:.2f}",
        'win', f"{result['winrate']:.1f}%",
        'avg', f"{result['avg_profit_pct']:.2f}%",
        'maxloss', f"{result['max_loss_pct']:.2f}%",
        'lev', params['leverage'],
        'risk', params['max_risk_pct'],
        'hard', params['hard_stop_profit'],
        'vol', params['min_volume_spike'],
        'ext', params['max_entry_extension'],
        'hold', params['max_hold_minutes'],
        'exits', result['exit_reasons'],
    )
