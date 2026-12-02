"""Fit the exact 2026 fold and score a timestamped public market snapshot."""
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

portfolio = __import__('runpy').run_path('research/ml-causal-portfolio.py')

def load(path):
    return json.loads(Path(path).read_text())

def vwap(levels, euros, quantity=None):
    filled = spent = 0.
    for price, available in levels:
        price, available = float(price), float(available)
        amount = min(available, (euros - spent) / price if quantity is None else quantity - filled)
        spent += amount * price
        filled += amount
        if (spent >= euros - 1e-8 if quantity is None else filled >= quantity - 1e-10):
            return spent / filled, filled
    return None

def execution(book, euros):
    bid, ask = float(book['bids'][0][0]), float(book['asks'][0][0])
    mid = (bid + ask) / 2
    buy = vwap(book['asks'], euros)
    sell = vwap(book['bids'], 0, buy[1]) if buy else None
    return dict(spreadBps=10000 * (ask - bid) / mid,
                buyVwap=buy[0] if buy else None, sellVwap=sell[0] if sell else None,
                buyBps=10000 * (buy[0] / mid - 1) if buy else None,
                sellBps=10000 * (1 - sell[0] / mid) if sell else None)

def main():
    assert vwap([[1, 10], [2, 10]], 20) == (20 / 15, 15)
    assert vwap([[1, 10]], 20) is None
    assert vwap([[1, 10]], 0, 5) == (1, 5)
    rows = load('ml-events.json')
    date, horizon = portfolio['year_start'], portfolio['HORIZON']
    times = np.array([r[0] for r in rows])
    x = np.array([r[2:-1] for r in rows])
    y = np.array([r[-1] for r in rows], dtype=float)
    train = (times + horizon <= date(2025)) & np.isfinite(y)
    calibration = (times >= date(2025)) & (times + horizon <= date(2026))
    model = HistGradientBoostingRegressor(max_iter=100, max_leaf_nodes=15,
        min_samples_leaf=100, l2_regularization=1, random_state=42).fit(x[train], y[train])
    threshold = float(np.quantile(model.predict(x[calibration]), .99))
    test = (times >= date(2026)) & (times + horizon <= date(2027))
    selected = model.predict(x[test]) >= threshold
    assert selected.sum() == 438 and (~np.isfinite(y[test][selected])).sum() == 15
    snapshot = load('ml-shadow-snapshot.json')
    scores = model.predict(np.array([r[1:] for r in snapshot['rows']]))
    diagnostics = []
    books = snapshot['books']
    for row, score in sorted(zip(snapshot['rows'], scores), key=lambda pair: (-pair[1], pair[0][0])):
        market = row[0]
        book = books.get(market)
        diagnostics.append(dict(market=market, score=float(score), eligible=bool(score >= threshold),
            observedAt=book['observedAt'] if book else None,
            execution={str(eur): execution(book, eur) for eur in (250, 1500)}
            if book and book['bids'] and book['asks'] else None))
    report = dict(mode='public-read-only pilot', slot=snapshot['slot'],
        aligned=snapshot['aligned'], threshold=threshold, historical2026=int(selected.sum()),
        universe=len(snapshot['markets']), eligible=sum(row['eligible'] for row in diagnostics),
        scored=len(diagnostics), failures=snapshot['failures'], diagnostics=diagnostics)
    ledger = __import__('runpy').run_path('research/ml-shadow-ledger.py')
    ledger['self_test']()
    observed_at = max((book['observedAt'] for book in books.values()), default=snapshot['started'])
    observation = dict(at=observed_at, slot=snapshot['slot'], books=books,
                       signals=[[row['market'], row['score']] for row in diagnostics],
                       day=snapshot['day'], coreTarget=snapshot['coreTarget'])
    report['paperLedgers'] = [ledger['replay']([observation], capital) for capital in (500, 3000)]
    report['coreTarget'] = snapshot['coreTarget']
    report['combinedLedgers'] = [ledger['replay']([observation], capital, core=True)
                                 for capital in (500, 3000)]
    assert isinstance(snapshot['btcUp7d'], bool)
    filtered = dict(observation, signals=[
        (market,score) for market,score in observation['signals']
        if snapshot['btcUp7d'] and snapshot['hourlyTurnover'][market] >= 40000
    ])
    report['btcUp7d'] = snapshot['btcUp7d']
    report['filteredEligible'] = sum(score >= threshold for _,score in filtered['signals'])
    report['ml4Ledgers'] = [ledger['replay']([observation], c, allocation=.25, max_positions=4)
                            for c in (500,3000)]
    report['filteredMl4Ledgers'] = [ledger['replay']([filtered], c, allocation=.25, max_positions=4)
                                    for c in (500,3000)]
    observation.update(btcUp7d=snapshot['btcUp7d'], hourlyTurnover=snapshot['hourlyTurnover'],
                       filteredSignals=filtered['signals'])
    Path('ml-shadow-observations.jsonl').write_text(json.dumps(observation) + '\n')
    Path('ml-shadow-pilot-report.json').write_text(json.dumps(report, indent=2))
    joblib.dump(dict(model=model, threshold=threshold), 'ml-shadow-2026.joblib')
    print(json.dumps({k:v for k,v in report.items() if k != 'diagnostics'}))
    print(json.dumps([row for row in diagnostics if row['eligible']][:5]))

if __name__ == '__main__':
    main()
