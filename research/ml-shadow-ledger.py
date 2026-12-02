"""Replay timestamped Bitvavo book snapshots in two isolated paper ledgers.

Input is JSONL: one event per observation, with at (Unix ms), books, and
optionally slot and signals (market, score). The input is append-only.
"""
import argparse
import json
from pathlib import Path

HOUR = 3_600_000
FEE = .003
THRESHOLD = .01980859454146719


def sweep(levels, amount, buy):
    value = units = 0.
    for price, depth in levels:
        price, depth = float(price), float(depth)
        if price <= 0 or depth <= 0:
            continue
        quantity = min(depth, (amount - value) / price if buy else amount - units)
        value += quantity * price
        units += quantity
        if (value if buy else units) >= amount * (1 - 1e-10):
            return value, units
    return None


def replay(events, capital, core=False, allocation=.5, max_positions=2):
    cash = peak = equity = float(capital)
    positions = {}
    journal = []
    slots = set()
    drawdown = 0.
    prev = -1
    paused = False
    core_units = core_mark = core_flow = 0.
    core_day = None
    for event in events:
        now = event['at']
        if now <= prev:
            raise ValueError('Observation timestamps must strictly increase')
        prev = now
        books = event['books']
        for market, position in list(positions.items()):
            book = books.get(market, {})
            fill = sweep(book.get('bids', []), position['units'], False)
            if fill is None:
                position['stale'] = True
                continue
            value, quantity = fill
            price = value / quantity
            position['mark'] = value * (1 - FEE)
            interrupted = position['stale'] or now - position['lastAt'] > HOUR
            position['lastAt'] = now
            reason = None
            if interrupted:
                reason = 'resume'
            elif price <= position['entryPrice'] * .95:
                reason = 'stop'
            elif price >= position['entryPrice'] * 1.10:
                reason = 'target'
            elif now >= position['at'] + 72 * HOUR:
                reason = 'timeout'
            if reason:
                cash += position['mark']
                journal.append(dict(at=now, market=market, action='exit', reason=reason,
                                    price=price, pnl=position['mark'] - position['stake']))
                del positions[market]
        btc = books.get('BTC-EUR', {})
        bids, asks = btc.get('bids', []), btc.get('asks', [])
        day = event.get('day')
        target = event.get('coreTarget')
        liquidation = sweep(bids, core_units, False) if core_units else None
        if liquidation:
            core_mark = liquidation[0] * (1 - FEE)
        if core and day is not None and day != core_day and target is not None and bids and asks:
            core_day = day
            midpoint = (float(bids[0][0]) + float(asks[0][0])) / 2
            total = cash + sum(p['mark'] for p in positions.values()) + core_units * midpoint
            delta = total * target - core_units * midpoint
            weekly = (day // (24 * HOUR) - 18993) % 7 == 0
            flow = 0.
            if (weekly or target == 0) and abs(delta) >= total * .05:
                if delta < 0:
                    fill = sweep(bids, min(core_units, -delta / midpoint), False)
                    if fill:
                        core_units -= fill[1]
                        flow = fill[0] * (1 - FEE)
                elif not paused and cash > 0 and 'BTC-EUR' not in positions:
                    fill = sweep(asks, min(cash, delta) / (1 + FEE), True)
                    if fill:
                        core_units += fill[1]
                        flow = -fill[0] * (1 + FEE)
                if flow:
                    cash += flow
                    core_flow += flow
                    liquidation = sweep(bids, core_units, False) if core_units else None
                    core_mark = liquidation[0] * (1 - FEE) if liquidation else core_units * midpoint
                    journal.append(dict(at=now, action='core_adjustment', target=target, cashFlow=flow))
        equity = core_mark + cash + sum(p['mark'] for p in positions.values())
        peak = max(peak, equity)
        drawdown = max(drawdown, 1 - equity / peak)
        paused |= drawdown >= .15
        if 'slot' not in event:
            continue
        slot = event['slot']
        if slot in slots:
            continue
        slots.add(slot)
        if slot % (6 * HOUR) or not 0 <= now - slot <= 15 * 60_000:
            journal.append(dict(at=now, slot=slot, action='missed'))
            continue
        for market, score in sorted(event['signals'], key=lambda pair: (-pair[1], pair[0])):
            if score < THRESHOLD:
                break
            reason = None
            if paused:
                reason = 'paused'
            elif market in positions or (market == 'BTC-EUR' and core_units > 1e-12):
                reason = 'same_asset'
            elif len(positions) >= max_positions:
                reason = 'position_limit'
            stake = min(cash, equity * allocation)
            book = books.get(market, {})
            fill = sweep(book.get('asks', []), stake / (1 + FEE), True) if stake else None
            if not reason and stake < 10:
                reason = 'cash'
            elif not reason and not fill:
                reason = 'depth'
            if reason:
                journal.append(dict(at=now, market=market, action='reject', reason=reason))
                continue
            value, units = fill
            liquidation = sweep(book.get('bids', []), units, False)
            cash -= stake
            mark = liquidation[0] * (1 - FEE) if liquidation else stake
            positions[market] = dict(at=now, entryPrice=value / units, units=units,
                                     stake=stake, mark=mark, stale=not liquidation, lastAt=now)
            journal.append(dict(at=now, market=market, action='entry', stake=stake,
                                price=value / units, score=score))
        assert cash >= -1e-8 and len(positions) <= max_positions
        equity = core_mark + cash + sum(p['mark'] for p in positions.values())
        drawdown = max(drawdown, 1 - equity / peak)
        paused |= drawdown >= .15
    realized = sum(row['pnl'] for row in journal if row['action'] == 'exit')
    assert abs(cash + sum(p['stake'] for p in positions.values()) - capital - realized - core_flow) < 1e-7
    return dict(capital=capital, cash=cash, equity=equity, drawdown=drawdown,
                paused=paused, coreUnits=core_units, positions=positions, journal=journal)


def self_test():
    book = dict(asks=[[100, 100]], bids=[[100, 100]])
    signal = dict(at=0, slot=0, books={'A': book}, signals=[['A', .1]])
    data = [signal, dict(at=1, slot=0, books={'A': book}, signals=[['A', .1]]),
            dict(at=HOUR, books={}), dict(at=2 * HOUR, books={'A': dict(bids=[[92, 100]])})]
    result = replay(data, 500)
    assert [r['action'] for r in result['journal']] == ['entry', 'exit']
    assert result['journal'][-1]['reason'] == 'resume'
    assert result == replay(data, 500)
    assert sweep([[100, 1]], 150, True) is None
    day = 18993 * 24 * HOUR
    combined = replay([dict(at=day, day=day, coreTarget=.5, slot=day,
                            books={'BTC-EUR': book, 'A': book},
                            signals=[['BTC-EUR', .2], ['A', .1]])], 500, core=True)
    assert 0 <= combined['cash'] < 2 and combined['coreUnits'] > 0
    assert [row['action'] for row in combined['journal']] == ['core_adjustment', 'reject', 'entry']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('observations', nargs='?', type=Path)
    args = parser.parse_args()
    self_test()
    if args.observations:
        events = [json.loads(line) for line in args.observations.read_text().splitlines() if line.strip()]
        print(json.dumps([replay(events, capital) for capital in (500, 3000)], indent=2))
    else:
        print('Ledger self-tests passed')
