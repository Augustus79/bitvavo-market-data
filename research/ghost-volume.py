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

def signals(prices, minimum_ratio):
    result = []
    for market, candles in prices.items():
        for t in range(start, end-72*hour, 6*hour):
            history = [candles.get(t-j*hour) for j in range(1,31)]
            if any(bar is None for bar in history):
                continue
            current = history[:6]
            past = history[6:]
            move = current[0][4]/past[0][4]-1
            base = sum(b[4]*b[5] for b in past)/24
            if move < .04 or base < 10000:
                continue
            ratio = sum(b[4]*b[5] for b in current)/6/base
            if ratio >= minimum_ratio:
                result.append((t,market,move,False))
    return sorted(result,key=lambda r:(r[0],-r[2],r[1]))

rows=[]
for ratio in (0,2,3):
    entries = signals(prices,ratio)
    for fee, friction, haircut in ((.006,.001,0),(.01,.0025,.10)):
        r=engine['simulate'](entries,prices,3000,fee,friction,haircut=haircut)
        rows.append(dict(ratio=ratio, signals=len(entries), fee=fee, friction=friction,
                         haircut=haircut, **r))
        print('VOLUME',json.dumps(dict(ratio=ratio, fee=fee, signals=len(entries),
             cagr=r['annualizedPct'], drawdown=r['hourlyDrawdownPct'], trades=r['closedTrades'],
             years={y:v['returnPct'] for y,v in r['yearly'].items()})))
assert rows[0]['signals'] >= rows[2]['signals'] >= rows[4]['signals'] > 0
Path('ghost-volume.json').write_text(json.dumps(rows,indent=2))
