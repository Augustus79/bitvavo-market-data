import copy
import unittest

from journal import DEADLINE_MS, SLOT_MS, score_slot, views


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        self.slot = 100 * SLOT_MS
        self.snapshot = {
            'slot': self.slot, 'books': {'BTC-EUR': {}}, 'aligned': True,
            'rows': [['BTC-EUR', 1], ['ETH-EUR', 2]],
            'btcUp7d': True, 'hourlyTurnover': {'BTC-EUR': 40000, 'ETH-EUR': 39999},
        }

    def predict(self, rows):
        self.assertEqual(rows, [[1], [2]])
        return [.03, .04]

    def test_on_time_score_and_frozen_filter(self):
        event = score_slot([], self.snapshot, self.slot + DEADLINE_MS, self.predict)
        self.assertEqual(event['slot'], self.slot)
        self.assertEqual(event['signals'], [['BTC-EUR', .03], ['ETH-EUR', .04]])
        self.assertEqual(event['filteredSignals'], [['BTC-EUR', .03]])
        self.assertNotIn('missedSlots', event)

    def test_late_score_is_not_an_entry_signal(self):
        event = score_slot([], self.snapshot, self.slot + DEADLINE_MS + 1, self.predict)
        self.assertEqual(event['scoreSlot'], self.slot)
        self.assertEqual(event['scores'][0], ['BTC-EUR', .03])
        self.assertNotIn('slot', event)
        self.assertNotIn('signals', event)
        self.assertEqual(event['missedSlots'], [{'slot': self.slot, 'reason': 'scored_late'}])

    def test_gaps_and_duplicate_attempt(self):
        old = [{'at': self.slot - 2*SLOT_MS + 1, 'slot': self.slot - 2*SLOT_MS}]
        current = score_slot(old, self.snapshot, self.slot + 3, self.predict)
        missed = [{'slot': self.slot - SLOT_MS, 'reason': 'no_timely_observation'}]
        self.assertEqual(current['missedSlots'], missed)
        repeated = score_slot(old + [current], self.snapshot, self.slot + 4,
                              lambda rows: self.fail('Duplicate score'))
        self.assertEqual(repeated['scoreStatus'], 'already_scored')
        self.assertNotIn('scoreSlot', repeated)
        self.assertNotIn('missedSlots', repeated)

    def test_collector_failure_then_retry(self):
        failed = score_slot([], None, self.slot + 1, lambda rows: self.fail('Missing data'))
        self.assertEqual(failed['scoreStatus'], 'collection_unavailable')
        self.assertNotIn('missedSlots', failed)
        late = score_slot([failed], self.snapshot, self.slot + DEADLINE_MS + 1, self.predict)
        self.assertEqual(late['missedSlots'][0]['slot'], self.slot)
        replay = lambda stream, cap, **kwargs: stream
        self.assertEqual(views([failed, late], {'replay': replay})['reference'][0], [late])

    def test_snapshot_crossing_boundary(self):
        prev = copy.deepcopy(self.snapshot)
        prev['slot'] -= SLOT_MS
        event = score_slot([], prev, self.slot + 1, lambda rows: self.fail('Misaligned data'))
        self.assertEqual(event['scoreStatus'], 'collection_crossed_slot')
        self.assertNotIn('slot', event)


if __name__ == '__main__':
    unittest.main()
