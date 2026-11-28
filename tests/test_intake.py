from tests.rig import RelayCase


class IntakeTests(RelayCase):
    def test_v1_roster_window_retry_cutoff_and_initialization(self):
        failure = self.event('POST', '/timing', 409, group_id='G')
        self.assertEqual(failure['code'], 'roster_not_sealed')
        self.event('POST', '/rosters', 409, group_id='G')
        self.event('POST', '/entries', group_id='G', runner_id='P', display_number='007')
        self.rig.restart('event', 'review')
        duplicate = self.event('POST', '/entries', 409, group_id='G', runner_id='P', display_number='7')
        self.assertEqual(duplicate['code'], 'duplicate_runner')
        self.event('POST', '/entries', group_id='G', runner_id='Q', display_number='007')
        roster = self.event('POST', '/rosters', group_id='G')
        self.assertEqual(roster, {'group_id': 'G', 'expected': 2, 'members': [
            {'runner_id': 'P', 'display_number': '007'}, {'runner_id': 'Q', 'display_number': '007'},
        ]})
        sealed = self.event('POST', '/entries', 409, group_id='G', runner_id='R', display_number='008')
        self.assertEqual(sealed['code'], 'roster_sealed')
        self.assertEqual(self.event('GET', '/rosters', group_id='G'), roster)
        self.assertEqual(self.event('POST', '/timing', group_id='G')['state'], 'open')
        first = self.observe('A10', 10, ['Q', 'P', 'Q'])
        self.assertEqual(first['candidates'], ['P', 'Q'])
        self.assertEqual(self.observe('A10', 10, ['P', 'Q']), first)
        self.assertEqual(self.observe('A10', 11, ['P', 'Q'], expected=409)['code'], 'observation_mismatch')
        missing = self.event('POST', '/cutoffs', 409, group_id='G')
        self.assertEqual((missing['code'], missing['received'], missing['expected']),
                         ('observations_incomplete', 1, 2))
        self.event('GET', '/cutoffs', 404, group_id='G')
        self.rig.restart('event', 'review')
        self.assertEqual(self.event('GET', '/state', group_id='G')['phase'], 'timing')
        self.assertEqual(self.event('GET', '/observations', group_id='G')['observations'], [first])
        second = self.observe('A12', 12, ['Q'])
        self.assertEqual(self.observe('EXTRA', 13, ['Q'], expected=409)['code'], 'observation_capacity')
        self.assertEqual(self.event('GET', '/observations', group_id='G')['observations'], [first, second])
        cutoff = self.event('POST', '/cutoffs', group_id='G')
        self.assertEqual(cutoff, {'group_id': 'G', 'observation_ids': ['A10', 'A12']})
        self.assertEqual(self.event('POST', '/cutoffs', group_id='G'), cutoff)
        self.assertEqual(self.event('GET', '/cutoffs', group_id='G'), cutoff)
        self.assertEqual(self.event('POST', '/timing', group_id='G')['state'], 'sealed')
        self.assertEqual(self.observe('LATE', 14, ['Q'], expected=409)['code'], 'timing_not_open')
        self.assertEqual(self.observe('A10', 10, ['P', 'Q']), first)
        sheet = self.review('GET', '/sheets', group_id='G')
        self.assertEqual(sheet['labels'], {'P': '007 (P)', 'Q': '007 (Q)'})
        self.assertEqual(sheet['assignment'], {'A10': 'P', 'A12': 'Q'})

    def test_v2_same_second_identity(self):
        self.ready_group(candidates=(('P',), ('Q',)), seconds=(10, 10))
        first = self.event('GET', '/observations', group_id='G', observation_id='A10')
        second = self.event('GET', '/observations', group_id='G', observation_id='A12')
        self.assertEqual(first, {'group_id': 'G', 'observation_id': 'A10', 'seconds': 10, 'candidates': ['P']})
        self.assertEqual(second, {'group_id': 'G', 'observation_id': 'A12', 'seconds': 10, 'candidates': ['Q']})
        self.assertEqual(self.event('GET', '/cutoffs', group_id='G')['observation_ids'], ['A10', 'A12'])

    def test_v3_foreign_and_invalid_candidates(self):
        self.open_group()
        self.open_group('H', ('R',))
        rejected = self.observe('A10', 10, ['P', 'R'], expected=400)
        self.assertEqual((rejected['code'], rejected['runners']), ('foreign_candidates', ['R']))
        self.assertEqual(self.observe('A10', 10, [], expected=400)['code'], 'candidates_required')
        for seconds in (None, True, '10', 10.0):
            with self.subTest(seconds=seconds):
                self.assertEqual(self.observe('A10', seconds, ['P'], expected=400)['code'], 'invalid_integer')
        self.assertEqual(self.event('GET', '/observations', group_id='G')['observations'], [])
        first = self.observe('A10', 10, ['P'])
        wide = self.observe('A12', 2 ** 80, ['Q'])
        self.assertEqual(wide['seconds'], 2 ** 80)
        self.event('POST', '/cutoffs', group_id='G')
        rejected = self.amend(candidates=['R'], expected=400)
        self.assertEqual(rejected['code'], 'foreign_candidates')
        self.event('GET', '/amendments', 404, request_id='E1')
        self.assertEqual(self.event('GET', '/observations', group_id='G')['observations'], [first, wide])
