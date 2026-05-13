import json
from pathlib import Path

import pandas as pd

DATA_DIR = Path('/freqtrade/user_data/data/binance/futures')
OUT = Path('/freqtrade/user_data/daily_movers_top3_5m.json')

frames = []
for path in sorted(DATA_DIR.glob('*_USDT_USDT-5m-futures.feather')):
    base = path.name.replace('-5m-futures.feather', '')
    pair = base.replace('_USDT_USDT', '/USDT:USDT')
    df = pd.read_feather(path, columns=['date', 'close'])
    if len(df) < 289:
        continue
    df['daily_change'] = df['close'] / df['close'].shift(288) - 1
    df['pair'] = pair
    frames.append(df[['date', 'pair', 'daily_change']].dropna())

if not frames:
    raise SystemExit('no data')

all_df = pd.concat(frames, ignore_index=True)
all_df['date'] = pd.to_datetime(all_df['date'], utc=True).dt.strftime('%Y-%m-%dT%H:%M:%S')

result = {}
for date, group in all_df.groupby('date', sort=True):
    if len(group) < 10:
        continue
    ranked = group.sort_values('daily_change', ascending=False)
    result[date] = {
        'gainers': ranked.head(3)['pair'].tolist(),
        'losers': ranked.tail(3).sort_values('daily_change', ascending=True)['pair'].tolist(),
    }

OUT.write_text(json.dumps(result, separators=(',', ':')))
print(f'wrote {OUT} with {len(result)} timestamps from {len(frames)} pairs')
