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


def collect():
    entries = {'compression': [], 'pullback': []}
    for market, candles in prices.items():
        for t in range(start, end-72*hour, 6*hour):
            history = [candles.get(t-j*hour) for j in range(1,97)]
            if any(bar is None for bar in history):
                continue
            current = history[0][4]
            prior = history[1:25]
            earlier = history[25:97]
            turnover = sum(b[4]*b[5] for b in history[:24])/24
            if turnover < 40000:
                continue
            # Historical candles only. Evaluate the signal at next hour open.
            upper = max(b[2] for b in prior)
            lower = min(b[3] for b in prior)
            old_range = (max(b[2] for b in earlier)/min(b[3] for b in earlier)-1)
            recent_range = upper/lower-1
            if 0 < recent_range <= .04 and old_range >= 2*recent_range and current > upper:
                entries['compression'].append((t,market,current/upper-1,False))
            old_close = history[-1][4]
            last_six_min = min(b[4] for b in history[1:7])
            high = max(b[4] for b in history[7:49])
            if high/old_close >= 1.08 and last_six_min/high <= .93 and current/last_six_min >= 1.025 and current < high:
                entries['pullback'].append((t,market,current/last_six_min-1,False))
    return {key:sorted(rows,key=lambda r:(r[0],-r[2],r[1])) for key,rows in entries.items()}

rows=[]
for rule, entries in collect().items():
    assert entries, rule
    for capital in (500,3000):
        for fee, friction, haircut in ((.006,.001,0),(.01,.0025,.10)):
            r=engine['simulate'](entries,prices,capital,fee,friction,haircut=haircut)
            rows.append(dict(rule=rule, signals=len(entries), capital=capital, fee=fee, friction=friction,
                             haircut=haircut, **r))
            print('PRICE_ACTION',json.dumps(dict(rule=rule, capital=capital, fee=fee, signals=len(entries),
                 cagr=r['annualizedPct'], drawdown=r['hourlyDrawdownPct'], trades=r['closedTrades'],
                 years={y:v['returnPct'] for y,v in r['yearly'].items()})))
Path('ghost-price-action.json').write_text(json.dumps(rows,indent=2))
