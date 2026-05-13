import json
from pathlib import Path

import pandas as pd

DATA_DIR = Path('/freqtrade/user_data/data/binance/futures')
OUT = Path('/freqtrade/user_data/daily_top3_gainers_90d_with_heat.json')
START = pd.Timestamp('2026-02-08 00:00:00', tz='UTC')
END = pd.Timestamp('2026-05-08 00:00:00', tz='UTC')
MIN_CANDLES_PER_DAY = 240

rows = []
for path in sorted(DATA_DIR.glob('*_USDT_USDT-5m-futures.feather')):
    base = path.name.replace('-5m-futures.feather', '')
    pair = base.replace('_USDT_USDT', '/USDT:USDT')
    try:
        df = pd.read_feather(path, columns=['date', 'open', 'close', 'volume'])
    except Exception:
        continue
    df['date'] = pd.to_datetime(df['date'], utc=True)
    df = df[(df['date'] >= START) & (df['date'] < END)].copy()
    if df.empty:
        continue
    df['day'] = df['date'].dt.strftime('%Y-%m-%d')
    daily = df.groupby('day').agg(
        day_open=('open', 'first'),
        day_close=('close', 'last'),
        candles=('close', 'size'),
        volume=('volume', 'sum'),
    ).reset_index()
    daily = daily[daily['candles'] >= MIN_CANDLES_PER_DAY]
    if daily.empty:
        continue
    daily['daily_change'] = daily['day_close'] / daily['day_open'] - 1
    daily['pair'] = pair
    rows.append(daily[['day', 'pair', 'daily_change', 'volume']])

all_daily = pd.concat(rows, ignore_index=True)
result = {}
for day, group in all_daily.groupby('day', sort=True):
    if len(group) < 20:
        continue
    ranked = group.sort_values(['daily_change', 'volume'], ascending=[False, False]).head(3)
    result[day] = {
        'pairs': ranked['pair'].tolist(),
        'third_change': float(ranked['daily_change'].iloc[-1]),
        'top_change': float(ranked['daily_change'].iloc[0]),
    }

OUT.write_text(json.dumps(result, separators=(',', ':')))
print(f'wrote {OUT} with {len(result)} days')
for day in sorted(result)[-5:]:
    print(day, result[day])
