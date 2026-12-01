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

def band_targets(offset):
    result = {}
    held = False
    for i, timestamp in enumerate(range(engine['START'], engine['END'], day)):
        if i % 7 == offset:
            closes = [daily[timestamp - j * day] for j in range(1,201)]
            ratio = closes[0] / (sum(closes)/len(closes))
            held = ratio >= .97 if held else ratio > 1.03
        result[timestamp] = int(held)
    return result

signals = json.loads(Path('reference/ml-causal-portfolio-signals.json').read_text())
assert len(signals) == 746
variants = [('ml', 0, None)] + [(label, offset, target)
    for offset in range(7) for label,target in [('progressive',core),('band',band_targets(offset))]]
rows = []
for capital in (500,3000):
    for fee, friction, haircut in ((.006,.001,0), (.01,.0025,.10)):
        for label, offset, target in variants:
            r = engine['simulate'](signals, prices, capital, fee, friction, haircut=haircut,
                                   core_targets=target, core_weight=.5 if target else 0,
                                   core_offset=offset)
            rows.append(dict(capital=capital, fee=fee, variant=label, offset=offset, **r))
baseline = next(r for r in rows if r['capital']==3000 and r['fee']==.006 and r['variant']=='ml')
band = next(r for r in rows if r['capital']==3000 and r['fee']==.006 and r['variant']=='band' and r['offset']==0)
assert abs(baseline['finalEquity']-6412.369177381226)<.001
assert abs(band['finalEquity']-8135.142928027399)<.001
Path('ghost-offsets-report.json').write_text(json.dumps(rows, indent=2))
from math import prod
for r in rows:
    years = r['yearly']
    ex24 = 100 * (prod(1+v['returnPct']/100 for y,v in years.items() if y!='2024')-1)
    summary = [r[k] for k in ('capital','fee','variant','offset','annualizedPct','hourlyDrawdownPct')]
    print('OFFSET', json.dumps(summary + [ex24, r['stats'].get('core_adjustments',0)]))
