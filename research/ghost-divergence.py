import gzip
import json
import runpy
from collections import defaultdict
from pathlib import Path

engine = runpy.run_path('research/ml-causal-portfolio.py')
engine['self_test']()
start, end, hour = (engine[k] for k in ('START','END','HOUR'))
prices = {}
for path in sorted(Path('input').glob('long-history-*/*-EUR-1h.jsonl.gz')):
    market = path.name.removesuffix('-1h.jsonl.gz')
    if market.split('-')[0] in ('USDC','USDT','EURC','DAI','EURT'):
        continue
    with gzip.open(path,'rt') as source:
        prices[market] = {bar[0]:bar for bar in map(json.loads,source)
                          if min(bar[1:5]) > 0 and bar[5] > 0}


def signals(prices, minimum_btc):
    result = []
    btc = prices['BTC-EUR']
    for market, candles in prices.items():
        if market == 'BTC-EUR':
            continue
        for t in range(start, end - 72*hour, 6*hour):
            history = [candles.get(t-j*hour) for j in range(1,26)]
            if any(bar is None for bar in history):
                continue
            turnover = sum(b[4]*b[5] for b in history[:24])/24
            if turnover < 40000:
                continue
            move = history[0][4]/history[-1][4]-1
            if move > -.08 or history[0][4] <= history[1][4]:
                continue
            if minimum_btc is not None:
                before, after = btc.get(t-25*hour), btc.get(t-hour)
                if not before or not after or after[4]/before[4]-1 < minimum_btc:
                    continue
            result.append((t,market,-move,False))
    return sorted(result,key=lambda r:(r[0],-r[2],r[1]))

rows=[]
for threshold in (None, -.02, 0):
    entries = signals(prices,threshold)
    for fee, friction, haircut in ((.006,.001,0),(.01,.0025,.10)):
        r=engine['simulate'](entries,prices,3000,fee,friction,haircut=haircut)
        rows.append(dict(threshold=threshold, signals=len(entries), fee=fee, friction=friction,
                         haircut=haircut, **r))
        print('DIVERGENCE',json.dumps(dict(threshold=threshold, fee=fee, signals=len(entries),
             cagr=r['annualizedPct'], drawdown=r['hourlyDrawdownPct'], trades=r['closedTrades'],
             years={y:v['returnPct'] for y,v in r['yearly'].items()})))
assert rows[0]['signals'] >= rows[2]['signals'] >= rows[4]['signals'] > 0
Path('ghost-divergence.json').write_text(json.dumps(rows,indent=2))
