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
rows = []
for capital in (500, 3000):
    for fee, friction, haircut in ((.006,.001,0), (.01,.0025,.10)):
        for label, weight, target in [('ml',0,None), ('progressive',.5,core), ('band',.5,band)]:
            use_ml = weight < 1
            r = engine['simulate'](signals if use_ml else [], prices, capital, fee, friction,
                                   haircut=haircut, core_targets=target,
                                   core_weight=weight)
            rows.append(dict(capital=capital, fee=fee, friction=friction, haircut=haircut,
                             coreCap=weight, variant=label, **r))
baseline = next(r for r in rows if r['capital']==3000 and r['fee']==.006 and r['coreCap']==0)
assert abs(baseline['finalEquity'] - 6412.369177381226) < .001
Path('ghost-shared-report.json').write_text(json.dumps(rows, indent=2))
for r in rows:
    if r['capital'] == 3000:
        print('GHOST_SHARED', json.dumps({k:r[k] for k in ('variant','coreCap','fee','finalEquity','hourlyDrawdownPct',
            'annualizedPct','closedTrades','refusals','stats')}))

for r in rows:
    if r['capital']==3000 and r['fee']==.006:
        print(r['variant'], {y:round(v['returnPct'],2) for y,v in r['yearly'].items()})
