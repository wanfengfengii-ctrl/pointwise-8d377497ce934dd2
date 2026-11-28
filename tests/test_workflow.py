import json
from pathlib import Path
import unittest

from operations.contract import pack
from tests.rig import Rig


class WorkflowTests(unittest.TestCase):
    def test_sample_races(self):
        sample_directory = Path(__file__).resolve().parent.parent / 'samples'
        for name in ('clear.json', 'same-second.json'):
            sample = json.loads((sample_directory / name).read_text(encoding='utf-8'))
            with self.subTest(sample=name), Rig() as rig:
                self.run_race(rig, sample)

    def run_race(self, rig, sample):
        group = sample['group_id']

        def call(role, method, path, expected=200, **fields):
            status, data = rig.request(role, method, path, **fields)
            self.assertEqual(status, expected, data)
            return data

        for runner in sample['members']:
            call('event', 'POST', '/entries', group_id=group, **runner)
        roster = call('event', 'POST', '/rosters', group_id=group)
        self.assertEqual(roster['expected'], len(sample['members']))
        call('event', 'POST', '/timing', group_id=group)
        for observation in sample['observations']:
            call('event', 'POST', '/observations', group_id=group, **observation)
        cutoff = call('event', 'POST', '/cutoffs', group_id=group)
        self.assertEqual(cutoff['observation_ids'], sorted(item['observation_id'] for item in sample['observations']))
        initial = call('review', 'GET', '/sheets', group_id=group)
        self.assertEqual(initial['assignment'], sample['initial_assignment'])
        if sample.get('amendment'):
            amendment = call('event', 'POST', '/amendments', group_id=group, **sample['amendment'])
            self.assertEqual(amendment['receipt'], sample['amendment']['request_id'])
        sheet = call('review', 'GET', '/sheets', group_id=group)
        self.assertEqual(sheet['assignment'], sample['expected_assignment'])
        self.assertEqual(sheet['observations'], initial['observations'])
        publication_id = sample['publication_id']
        for index, decision in enumerate(sample['decisions']):
            receipt = call('review', 'POST', '/decisions', group_id=group, **decision)
            self.assertEqual(receipt['receipt'], decision['request_id'])
            if index == 0:
                partial = call('event', 'POST', '/publications', 409, group_id=group, publication_id=publication_id)
                self.assertEqual(partial['code'], 'decisions_incomplete')
        actual = call('event', 'POST', '/publications', group_id=group, publication_id=publication_id)
        self.assertEqual(actual['rows'], sample['expected_rows'])
        self.assertEqual(actual['receipt'], publication_id)
        self.assertEqual(call('event', 'GET', '/publications', publication_id=publication_id), actual)
        print('POINTWISE_SCENARIO ' + pack({
            'case_id': sample['case_id'],
            'input': {key: sample.get(key) for key in ('group_id', 'members', 'observations', 'amendment', 'decisions')},
            'expected': {'assignment': sample['expected_assignment']},
            'actual': {'assignment': sheet['assignment']},
            'downstream_expected': {'rows': sample['expected_rows'], 'receipt': publication_id},
            'downstream_actual': {'rows': actual['rows'], 'receipt': actual['receipt']},
            'code_paths': ['review/matching.py', 'review/decisions.py', 'publication/results.py', 'publication/provenance.py'],
            'oracle': '手算两人一对一归属，再按原报时的整数秒及报时号排列逐人裁定。',
        }))
