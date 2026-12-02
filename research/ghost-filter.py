import gzip
import json
import runpy
from pathlib import Path

engine = runpy.run_path('research/ml-causal-portfolio.py')
engine['self_test']()
day = 24 * engine['HOUR']
prices = {}
for path in sorted(Path('input').glob('long-history-*/*-EUR-1h.jsonl.gz')):
    with gzip.open(path, 'rt') as source:
        prices[path.name.removesuffix('-1h.jsonl.gz')] = {
            bar[0]: bar for bar in map(json.loads, source)
            if all(value > 0 for value in bar[1:5]) and bar[5] > 0
        }

def targets(daily, start, end):
    result = {}
    for timestamp in range(start, end, day):
        closes = [daily.get(timestamp - i * day) for i in range(1, 201)]
        if any(close is None for close in closes):
            continue
        result[timestamp] = sum(closes[0] > sum(closes[:n])/n for n in (20, 50, 100, 200))/4
    return result

assert targets({-i*day: 201-i for i in range(1, 201)} | {0: 0}, 0, day) == {0: 1}
path, = Path('input').glob('long-history-*/BTC-EUR-1d.jsonl.gz')
with gzip.open(path, 'rt') as source:
    daily = {bar[0]: bar[4] for bar in map(json.loads, source)}
core = targets(daily, engine['START'], engine['END'])
band = {}
held = False
for i, timestamp in enumerate(range(engine['START'], engine['END'], day)):
    if i % 7 == 0:
        closes = [daily[timestamp - j * day] for j in range(1,201)]
        ratio = closes[0] / (sum(closes)/len(closes))
        held = ratio >= .97 if held else ratio > 1.03
    band[timestamp] = int(held)
signals = json.loads(Path('reference/ml-causal-portfolio-signals.json').read_text())
assert len(signals) == 746
def features(signal):
    t, market, _, _ = signal
    candles = prices[market]
    btc = prices['BTC-EUR']
    window = [candles.get(t-j*engine['HOUR']) for j in range(1,25)]
    turnover = sum(b[4]*b[5] for b in window if b)/24
    now = btc.get(t-engine['HOUR'])
    prior = btc.get(t-169*engine['HOUR'])
    return turnover, bool(now and prior and now[4]>prior[4])

from math import prod
labels = [(sig,*features(sig)) for sig in signals]
rows=[]
for threshold,trend in ((0,False),(40000,False),(100000,False),(0,True),(40000,True),(100000,True)):
    entries=[sig for sig,volume,up in labels if volume>=threshold and (not trend or up)]
    for fee,friction,haircut in ((.006,.001,0),(.01,.0025,.10)):
        r=engine['simulate'](entries,prices,3000,fee,friction,haircut=haircut,allocation=.25,max_positions=4)
        recent=100*(prod(1+v['returnPct']/100 for m,v in r['monthly'].items()
                         if '2025-11'<=m<='2026-10')-1)
        if threshold==0 and not trend and fee==.006:
            assert abs(recent-15.1625)<.001
        row=dict(threshold=threshold,trend=trend,fee=fee,recent=recent,
                 count=len(entries),cagr=r['annualizedPct'],dd=r['hourlyDrawdownPct'],
                 recentClosed=sum(1761955200000<=t['exit']<1793491200000 for t in r['trades']))
        print('FILTER',json.dumps(row))
        rows.append(dict(summary=row,**r))
Path('ghost-filter-report.json').write_text(json.dumps(rows,indent=2))
