"""Replay the frozen ML comparison from immutable public observations."""
import json
import runpy
from pathlib import Path

import joblib
import numpy as np

def load_events(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

def views(events, ledger):
    return {
        label: [ledger['replay'](stream, cap, allocation=.25, max_positions=4)
                for cap in (500,3000)]
        for label,stream in (
            ('reference',events),
            ('filtered',[dict(e,signals=e['filteredSignals']) for e in events]),
        )
    }

ledger=runpy.run_path('research/ml-shadow-ledger.py')
ledger['self_test']()
events=load_events(Path('previous/observations.jsonl'))
snapshot=json.loads(Path('ml-shadow-snapshot.json').read_text())
frozen=joblib.load('frozen/ml-shadow-2026.joblib')
assert abs(frozen['threshold']-ledger['THRESHOLD'])<1e-12
books=snapshot['books']
at=max(book['observedAt'] for book in books.values())
assert not events or at>events[-1]['at']
event=dict(at=at,books=books,filteredSignals=[])
if at-snapshot['slot']<=15*60_000 and snapshot['aligned']:
    scores=frozen['model'].predict(np.array([r[1:] for r in snapshot['rows']]))
    signals=[[row[0],float(score)] for row,score in zip(snapshot['rows'],scores)]
    event.update(slot=snapshot['slot'],signals=signals,filteredSignals=[
        [market,score] for market,score in signals if snapshot['btcUp7d']
        and snapshot['hourlyTurnover'][market]>=40000])
events.append(event)
Path('observations.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in events))
result=views(events,ledger)
Path('ghost-journal.json').write_text(json.dumps(result,indent=2))
print('GHOST_JOURNAL',json.dumps(dict(events=len(events),previous=len(events)-1,
      aligned='slot' in event, books=len(books), positions={
      key:[len(r['positions']) for r in values] for key,values in result.items()})))
