"""Score Ghost once per observed UTC slot and account for missed decisions."""
import json
import math
import runpy
import time
from pathlib import Path

SLOT_MS = 6 * 60 * 60 * 1000
DEADLINE_MS = 15 * 60 * 1000


def score_slot(events, snapshot, observed_at, predict):
    if events and observed_at <= events[-1]['at']:
        raise ValueError('Observation time must advance')

    current = observed_at // SLOT_MS * SLOT_MS
    books = snapshot['books'] if snapshot else {}
    event = dict(at=observed_at, books=books, filteredSignals=[], attemptedSlot=current)
    scored = {e.get('scoreSlot', e.get('slot')) for e in events}
    decided = {e['slot'] for e in events if 'slot' in e}
    missed = {m['slot'] for e in events for m in e.get('missedSlots', [])}
    first = current
    if events:
        launch = events[0]
        first = launch.get('attemptedSlot', (launch['at'] + SLOT_MS - 1) // SLOT_MS * SLOT_MS)

    if snapshot is None:
        event['scoreStatus'] = 'collection_unavailable'
    elif snapshot['slot'] != current:
        event['scoreStatus'] = 'collection_crossed_slot'
    elif current in scored:
        event['scoreStatus'] = 'already_scored'
    else:
        rows = snapshot['rows']
        values = predict([r[1:] for r in rows])
        signals = [[row[0], float(value)] for row, value in zip(rows, values, strict=True)]
        if not signals or not all(math.isfinite(value) for _, value in signals):
            raise ValueError('Expected finite predictions for the observed markets')
        event.update(scoreSlot=current, scoreStatus='scored_late', scores=signals)
        timely = snapshot['aligned'] and observed_at - current <= DEADLINE_MS
        if timely:
            event.update(slot=current, signals=signals, scoreStatus='scored_on_time')
            event['filteredSignals'] = [
                [market, score] for market, score in signals if snapshot['btcUp7d']
                and snapshot['hourlyTurnover'][market] >= 40000
            ]
            decided.add(current)

    for slot in range(first, current + SLOT_MS, SLOT_MS):
        if slot in decided or slot in missed or observed_at - slot <= DEADLINE_MS:
            continue
        reason = event['scoreStatus'] if slot == current else 'no_timely_observation'
        event.setdefault('missedSlots', []).append(dict(slot=slot, reason=reason))
    return event


def views(events, ledger):
    observations = [e for e in events if e['books']]
    return {
        label: [ledger['replay'](stream, cap, allocation=.25, max_positions=4)
                for cap in (500, 3000)]
        for label, stream in (
            ('reference', observations),
            ('filtered', [dict(e, signals=e['filteredSignals']) for e in observations]),
        )
    }


def main():
    import joblib
    import numpy as np

    ledger = runpy.run_path('research/ml-shadow-ledger.py')
    ledger['self_test']()
    old = Path('previous/observations.jsonl').read_text(encoding='utf-8')
    events = [json.loads(line) for line in old.splitlines()]
    snapshot_path = Path('ml-shadow-snapshot.json')
    snapshot = json.loads(snapshot_path.read_text(encoding='utf-8')) if snapshot_path.exists() else None
    frozen = joblib.load('frozen/ml-shadow-2026.joblib')
    if abs(frozen['threshold'] - ledger['THRESHOLD']) >= 1e-12:
        raise ValueError('Frozen threshold does not match the ledger')
    observed_at = time.time_ns() // 1_000_000
    event = score_slot(events, snapshot, observed_at, lambda rows: frozen['model'].predict(np.array(rows)))
    events.append(event)
    result = views(events, ledger)
    Path('observations.jsonl').write_text(old + ('' if old.endswith('\n') or not old else '\n') + json.dumps(event) + '\n', encoding='utf-8')
    Path('ghost-journal.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    coverage = dict(
        lastAttemptedSlot=event['attemptedSlot'],
        lastScoreStatus=event['scoreStatus'],
        onTimeSlots=[e['slot'] for e in events if 'slot' in e],
        scoredSlots=[e.get('scoreSlot', e.get('slot')) for e in events
                     if 'scoreSlot' in e or 'slot' in e],
        missedSlots=[{**m, 'detectedAt': e['at']} for e in events for m in e.get('missedSlots', [])],
    )
    Path('ghost-slot-coverage.json').write_text(json.dumps(coverage, indent=2), encoding='utf-8')
    print('GHOST_SLOT', json.dumps(dict(
        slot=event['attemptedSlot'], status=event['scoreStatus'],
        scoredMarkets=len(event.get('scores', [])), missedSlots=event.get('missedSlots', []),
    )))


if __name__ == '__main__':
    main()
