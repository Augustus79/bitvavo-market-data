"""Reconstruct the causal Top 1% portfolio from hourly OHLCV."""
import gzip
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import product
from pathlib import Path

HOUR = 3_600_000
HORIZON = 72 * HOUR
START = int(datetime(2022, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
END = int(datetime(2026, 11, 28, tzinfo=timezone.utc).timestamp() * 1000)


def year_start(year):
    return int(datetime(year, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)


def select_signals(rows):
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingRegressor

    times = np.array([row[0] for row in rows], dtype=np.int64)
    features = np.array([row[2:-1] for row in rows], dtype=float)
    labels = np.array([row[-1] for row in rows], dtype=float)
    known = np.isfinite(labels)
    signals = []
    counts = {}
    for year in range(2022, 2027):
        train = (times + HORIZON <= year_start(year - 1)) & known
        calibration = (times >= year_start(year - 1)) & (times + HORIZON <= year_start(year))
        test = (times >= year_start(year)) & (times + HORIZON <= year_start(year + 1))
        model = HistGradientBoostingRegressor(
            max_iter=100, max_leaf_nodes=15, min_samples_leaf=100,
            l2_regularization=1, random_state=42,
        ).fit(features[train], labels[train])
        threshold = np.quantile(model.predict(features[calibration]), .99)
        indices = np.flatnonzero(test)
        scores = model.predict(features[test])
        selected = [(int(times[i]), rows[i][1], float(score), not bool(known[i]))
                    for i, score in zip(indices, scores) if score >= threshold]
        counts[year] = [len(selected), sum(signal[3] for signal in selected)]
        signals.extend(selected)
    assert counts == {2022: [25, 0], 2023: [74, 3], 2024: [209, 28],
                      2025: [0, 0], 2026: [438, 15]}, counts
    return sorted(signals, key=lambda signal: (signal[0], -signal[2], signal[1]))


def simulate(signals, prices, capital, fee, friction, start=START, end=END, haircut=0, core_targets=None, core_weight=0, core_offset=0, allocation=.5, max_positions=2, entry_delay=0):
    cash = peak = equity = capital
    core_qty = core_mark = core_cash_flow = 0.
    drawdown = 0
    active = {}
    arrivals = defaultdict(list)
    for signal in signals:
        arrivals[min(end - HOUR, signal[0] + entry_delay * HOUR)].append(signal)
    pending = []
    stats = Counter()
    refusals = Counter()
    realized = defaultdict(float)
    trade_log = []
    month_end = {}
    year_end = {}
    gap_loss = 0.
    entry_multiplier = (1 + fee / 2) * (1 + friction)
    exit_multiplier = (1 - fee / 2) * (1 - friction)

    def settle(market, price, timestamp, reason):
        nonlocal cash, gap_loss
        position = active.pop(market)
        proceeds = position['quantity'] * price * exit_multiplier
        pnl = proceeds - position['stake']
        cash += proceeds
        if reason in ('gap_resume', 'stop_gap'):
            reference = position['last'] if reason == 'gap_resume' else position['stop']
            gap_loss += max(0., reference - price) * position['quantity'] * exit_multiplier
        month = datetime.fromtimestamp(timestamp / 1000, timezone.utc).strftime('%Y-%m')
        realized[month] += pnl
        trade_log.append(dict(market=market, signal=position['signal'], entry=position['entry'],
                              exit=timestamp, pnl=pnl, reason=reason,
                              missing_original_label=position['missing_label']))
        stats[reason] += 1

    for timestamp in range(start, end, HOUR):
        # Opening fills are settled before new orders. Intrabar fills never fund an opening order.
        for market, position in list(active.items()):
            bar = prices[market].get(timestamp)
            if bar is None:
                if not position['interrupted']:
                    stats['interruptions'] += 1
                position['interrupted'] = True
                stats['unpriced_position_hours'] += 1
                continue
            opening = bar[1]
            if position['interrupted']:
                settle(market, opening * (1 - haircut), timestamp, 'gap_resume')
            elif opening < position['stop']:
                settle(market, opening, timestamp, 'stop_gap')
            elif opening == position['stop']:
                settle(market, opening, timestamp, 'stop')
            elif opening >= position['target']:
                settle(market, position['target'], timestamp, 'target')

        # Use the last observable close for existing inventory when sizing at the open.
        sizing_equity = cash + sum(p['quantity'] * p['last'] * exit_multiplier
                                   for p in active.values())
        if core_targets is not None:
            btc = prices['BTC-EUR'].get(timestamp)
            day = 24 * HOUR
            if btc and timestamp in core_targets:
                target = core_weight * core_targets[timestamp]
                opening = btc[1]
                total = sizing_equity + core_qty * opening
                delta = total * target - core_qty * opening
                if ((timestamp - start) % (7 * day) == core_offset * day or target == 0) and abs(delta) >= total * .05:
                    turnover = 0.
                    if delta < 0:
                        sold = min(core_qty, -delta / opening)
                        core_qty -= sold
                        turnover = sold * opening * exit_multiplier
                    elif 'BTC-EUR' not in active:
                        turnover = -min(cash, delta * entry_multiplier)
                        core_qty -= turnover / (opening * entry_multiplier)
                    cash += turnover
                    core_cash_flow += turnover
                    stats['core_adjustments'] += int(turnover != 0)
            if btc:
                core_mark = btc[4]
            sizing_equity += core_qty * (btc[1] if btc else core_mark)
        waiting = []
        for signal in pending + arrivals.get(timestamp, []):
            signal_time, market, _, missing_label = signal
            if timestamp >= signal_time + HORIZON:
                refusals['no_entry_before_deadline'] += 1
                continue
            if market in active or (market == 'BTC-EUR' and core_qty > 0):
                refusals['same_asset'] += 1
                continue
            if len(active) >= max_positions:
                refusals['position_limit'] += 1
                continue
            bar = prices[market].get(timestamp)
            if bar is None:
                waiting.append(signal)
                continue
            stake = min(cash, sizing_equity * allocation)
            if stake < 10:
                refusals['insufficient_cash'] += 1
                continue
            opening = bar[1]
            cash -= stake
            active[market] = dict(quantity=stake / (opening * entry_multiplier), stake=stake,
                                  stop=opening * .95, target=opening * 1.10,
                                  last=opening, interrupted=False, signal=signal_time,
                                  missing_label=missing_label, entry=timestamp)
            stats['entries'] += 1
            assert cash >= -1e-8 and len(active) <= max_positions
        pending = waiting

        for market, position in list(active.items()):
            bar = prices[market].get(timestamp)
            if bar is None:
                continue
            stop_hit = bar[3] <= position['stop']
            target_hit = bar[2] >= position['target']
            if stop_hit:
                stats['ambiguous_bars'] += int(target_hit)
                settle(market, position['stop'], timestamp + HOUR - 1, 'stop')
            elif target_hit:
                settle(market, position['target'], timestamp + HOUR - 1, 'target')
            elif timestamp + HOUR >= position['signal'] + HORIZON:
                settle(market, bar[4], timestamp + HOUR - 1, 'timeout')
            else:
                position['last'] = bar[4]

        stats['unpriced_portfolio_hours'] += int(any(p['interrupted'] for p in active.values()))
        equity = cash + sum(p['quantity'] * p['last'] * exit_multiplier
                            * (1 - haircut if p['interrupted'] else 1) for p in active.values()) + core_qty * core_mark * exit_multiplier
        peak = max(peak, equity)
        drawdown = max(drawdown, 1 - equity / peak)
        when = datetime.fromtimestamp((timestamp + HOUR - 1) / 1000, timezone.utc)
        month_end[when.strftime('%Y-%m')] = equity
        year_end[str(when.year)] = equity

    refusals['end_of_data'] += len(pending)
    assert stats['entries'] + sum(refusals.values()) == len(signals)
    assert stats['entries'] == len(trade_log) + len(active)
    assert abs(cash + sum(p['stake'] for p in active.values()) - capital
               - sum(realized.values()) - core_cash_flow) < 1e-7

    def periods(snapshots):
        prior = capital
        result = {}
        for period, value in snapshots.items():
            result[period] = dict(equity=value, pnl=value - prior, returnPct=100 * (value / prior - 1))
            prior = value
        return result

    return dict(finalEquity=equity, finalCash=cash, openPositions=len(active), coreUnits=core_qty,
                annualizedPct=100 * ((equity / capital) ** (365.25 * 24 * HOUR / (end - start)) - 1),
                hourlyDrawdownPct=100 * drawdown, refused=sum(refusals.values()),
                refusals=dict(refusals), gapLoss=gap_loss, stats=dict(stats),
                closedTrades=len(trade_log), monthly=periods(month_end), yearly=periods(year_end),
                trades=trade_log)


def self_test():
    bar = [0, 100, 101, 99, 100, 1]
    signal = [(0, 'A', 1, True)]
    prices = {'A': {0: bar, 2 * HOUR: [0, 80, 90, 75, 80, 1]}}
    result = simulate(signal, prices, 100, 0, 0, start=0, end=3 * HOUR)
    assert result['finalCash'] == 90 and result['gapLoss'] == 10
    assert result['stats']['interruptions'] == result['stats']['unpriced_portfolio_hours'] == 1
    stressed = simulate(signal, prices, 100, 0, 0, start=0, end=3 * HOUR, haircut=.1)
    assert stressed['finalCash'] == 86
    ambiguous = {'A': {0: [0, 100, 120, 90, 100, 1]}}
    result = simulate(signal, ambiguous, 100, 0, 0, start=0, end=HOUR)
    assert result['finalCash'] == 97.5 and result['stats']['ambiguous_bars'] == 1
    delayed = {'A': {HOUR: bar}}
    result = simulate(signal, delayed, 100, 0, 0, start=0, end=2 * HOUR)
    assert result['finalCash'] == 50 and result['openPositions'] == 1
    assert result['finalEquity'] == 100 and result['closedTrades'] == 0
    crowded = [(0, 'A', 3, False), (0, 'A', 2, True), (0, 'B', 1, False), (0, 'C', 0, False)]
    result = simulate(crowded, {'A': ambiguous['A'], 'B': {0: bar}}, 100, 0, 0, start=0, end=HOUR)
    assert result['refusals']['same_asset'] == result['refusals']['position_limit'] == 1
    assert result['stats']['entries'] == 2


def main():
    self_test()
    with open('ml-events.json') as source:
        signals = select_signals(json.load(source))
    prices = {}
    for path in sorted(Path('input').glob('long-history-*/*-EUR-1h.jsonl.gz')):
        market = path.name.removesuffix('-1h.jsonl.gz')
        assert market not in prices, market
        with gzip.open(path, 'rt') as source:
            prices[market] = {bar[0]: bar for bar in map(json.loads, source)
                              if all(value > 0 for value in bar[1:5]) and bar[5] > 0}
    results = []
    for capital, fee, friction, haircut in product(
        (500, 3000), (.0025, .006, .01), (0, .001, .0025), (0, .10)
    ):
        results.append(dict(capital=capital, fee=fee, slippagePlusSpreadPerOrder=friction,
                            interruptionHaircut=haircut,
                            **simulate(signals, prices, capital, fee, friction, haircut=haircut)))
    prior = dict(finalEquity=7497.34, annualizedPct=20.525, hourlyDrawdownPct=17.268,
                 closedTrades=118)
    baseline = next(row for row in results if
                    (row['capital'], row['fee'], row['slippagePlusSpreadPerOrder'],
                     row['interruptionHaircut']) == (3000, .006, .001, 0))
    comparison = {key: baseline[key] - value for key, value in prior.items()}
    report = dict(signalCount=len(signals), missingLabels=sum(s[3] for s in signals),
                  priorReference=prior, baselineDifference=comparison, results=results)
    with open('ml-causal-portfolio-report.json', 'w') as out:
        json.dump(report, out, indent=2)
    with open('ml-causal-portfolio-signals.json', 'w') as out:
        json.dump(signals, out)
    print('BASELINE_YEARLY', json.dumps(baseline['yearly']))
    print('BASELINE_MONTHLY', json.dumps(baseline['monthly']))
    print(json.dumps({**report, 'results': [
        {k: v for k, v in row.items() if k not in ('monthly', 'yearly', 'trades')}
        for row in results]}, separators=(',', ':')))


if __name__ == '__main__':
    main()
