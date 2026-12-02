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
for label, target in [('ml', None), ('band', band)]:
    for allocation, limit in ((.5,2),(.35,2),(.25,2),(.25,3),(.25,4)):
        for fee, friction, haircut in ((.006,.001,0), (.01,.0025,.10)):
            r = engine['simulate'](signals, prices, 3000, fee, friction, haircut=haircut,
                                   core_targets=target, core_weight=.5 if target else 0,
                                   allocation=allocation, max_positions=limit)
            result = dict(variant=label, allocation=allocation, limit=limit, fee=fee, **r)
            rows.append(result)
            if allocation == .5 and fee == .006:
                assert abs(r['finalEquity']-{'ml':6412.369177381226,'band':8135.142928027399}[label])<.001
            late = 100*((1+r['yearly']['2025']['returnPct']/100)
                        *(1+r['yearly']['2026']['returnPct']/100)-1)
            print('SIZE', json.dumps([label,allocation,limit,fee,r['annualizedPct'],
                  r['hourlyDrawdownPct'],late,r['closedTrades']]))
Path('ghost-sizing-report.json').write_text(json.dumps(rows, indent=2))
