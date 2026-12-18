import json
from collections import Counter
from itertools import product
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import ticket_demo as demo
import tracegap as tg


ROOT = Path(__file__).resolve().parent


def read_policy(name):
    return set(json.loads((ROOT / name).read_text())['drop'])


class TraceGapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = tg.read_cases(ROOT / 'cases')
        cls.proposal = read_policy('proposed.json')

    def test_actual_deliveries(self):
        self.assertEqual(demo.exercise('healthy')[1], 1)
        for case in ('queue_redelivery', 'send_retried'):
            self.assertEqual(demo.exercise(case)[1], 2)
        self.assertEqual(demo.exercise('render_failed')[1], 0)

    def test_generated_fixtures_match(self):
        with TemporaryDirectory() as tmp:
            demo.generate(tmp)
            self.assertEqual(tg.read_cases(tmp), self.samples)

    def test_labels_and_random_ids_do_not_supply_evidence(self):
        data, _ = demo.exercise('healthy')
        a = tg.sample('x', 'a', [data])
        data['resourceLogs'][0]['scopeLogs'][0]['logRecords'][0]['body'] = {'stringValue':'abc-123'}
        b = tg.sample('y', 'b', [data])
        self.assertEqual(tg.distance(a, b, a.counts), 0)
        self.assertEqual(len(tg.audit([a, b], set())['base_blind_pairs']), 1)

    def test_repeats_with_same_label_are_never_compared(self):
        a, b = self.samples[:2]
        self.assertEqual(tg.audit([a, a, b], set())['cross_label_pairs'], 2)

    def test_baseline_gap_is_reported_separately(self):
        result = tg.audit(self.samples, set())
        self.assertEqual(result['cross_label_pairs'], 66)
        self.assertEqual(result['base_blind_pairs'],
                         [['provider_busy/run.jsonl', 'provider_down/run.jsonl']])
        self.assertEqual(result['new_blind_pairs'], [])
        self.assertEqual(result['retain'], [])

    def test_lowest_byte_repair(self):
        result = tg.audit(self.samples, self.proposal)
        self.assertEqual(len(result['new_blind_pairs']), 2)
        self.assertEqual(result['retain'], ['queue/lease'])
        self.assertEqual(result['extra_record_bytes'], 480)
        self.assertEqual(result['new_blind_pairs'][0]['removed_differences']['queue/lease'], [2, 1])
        fixed = set(result['policy_after_repair']['drop'])
        self.assertEqual(tg.audit(self.samples, fixed)['new_blind_pairs'], [])
        self.assertEqual(sum(result['event_record_bytes'][k] for k in fixed), 2524)
        self.assertEqual(sum(result['event_record_bytes'].values()), 5528)

    def test_allowing_a_missing_record(self):
        result = tg.audit(self.samples, self.proposal, loss=1)
        self.assertEqual(len(result['new_blind_pairs']), 17)
        self.assertEqual(set(result['retain']), self.proposal)

    def test_distance_matches_brute_force(self):
        # Enumerate every possible retained vector on three event types.
        keys = 'abc'
        vectors = list(product(range(3), repeat=3))
        def options(v):
            return {k: sum(v)-sum(k) for k in product(*(range(x+1) for x in v))}
        def sample(v):
            return tg.Sample('', '', Counter(dict(zip(keys, v))), Counter())
        for x, y in product(vectors, repeat=2):
            left, right = options(x), options(y)
            expected = min(max(left[k], right[k]) for k in left.keys() & right.keys())
            self.assertEqual(tg.distance(sample(x), sample(y), keys), expected)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            tg.audit(self.samples, {'unknown'})
        with self.assertRaises(ValueError):
            tg.audit(self.samples, set(), -1)
        with self.assertRaises(ValueError):
            tg.sample('x', 'a', [{}])

    def test_job_summary_and_exit_codes(self):
        with TemporaryDirectory() as tmp:
            summary = Path(tmp)/'summary.md'
            def cli(path):
                return subprocess.run([sys.executable, 'tracegap.py', 'cases', str(path),
                                       '--summary', str(summary)], cwd=ROOT, capture_output=True)
            self.assertEqual(cli('proposed.json').returncode, 1)
            self.assertIn('Retain `queue/lease`', summary.read_text(encoding='utf-8'))
            full = Path(tmp)/'all.json'
            full.write_text('{"drop":[]}')
            self.assertEqual(cli(full).returncode, 0)
            full.write_text('{"drop":false}')
            self.assertEqual(cli(full).returncode, 2)


if __name__ == '__main__':
    unittest.main()
