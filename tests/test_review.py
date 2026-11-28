from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.rig import RelayCase


class ReviewTests(RelayCase):
    def test_v4_handover_compatible_amendment_and_formal_decisions(self):
        self.open_group()
        first = self.event('GET', '/handover', group_id='G')
        self.assertEqual(first['review_status'], 'not_ready')
        self.assertIsNone(first['unresolved'])
        self.event('GET', '/handover', 404, group_id='unknown')
        self.observe('A10', 10, ['P', 'Q'])
        self.observe('A12', 12, ['Q', 'P'])
        self.event('POST', '/cutoffs', group_id='G')
        initial = self.review('GET', '/sheets', group_id='G')
        self.assertEqual(initial['assignment'], {'A10': 'P', 'A12': 'Q'})
        amendment = self.amend()
        self.assertEqual(amendment['receipt'], 'E1')
        sheet = self.review('GET', '/sheets', group_id='G')
        self.assertEqual(sheet['assignment'], {'A10': 'Q', 'A12': 'P'})
        self.assertEqual(sheet['candidates'], {'A10': ['P', 'Q'], 'A12': ['P']})
        self.assertEqual(sheet['observations'], initial['observations'])
        self.assertEqual(sheet['decisions'], [])
        decision = self.decide('J10', 'A10', 'Q')
        handover = self.event('GET', '/handover', group_id='G')
        self.assertEqual(handover['known_amendments'], [amendment])
        self.assertEqual(handover['pending'], [])
        self.assertEqual(handover['unresolved'], ['A12'])
        self.assertEqual(handover['decisions'], [{
            key: decision[key] for key in ('request_id', 'group_id', 'observation_id', 'runner_id')
        }])
        self.assertEqual(self.decide('J12', 'A12', 'P')['receipt'], 'J12')
        self.assertEqual(self.event('GET', '/handover', group_id='G')['unresolved'], [])

    def test_v5_conflict_preserves_evidence(self):
        self.ready_group()
        original = self.decide('J10', 'A10', 'P')
        status, amendment = self.rig.request('event', 'POST', '/amendments', request_id='E1',
                                              group_id='G', observation_id='A12', candidates=['P'])
        if original['status'] == amendment.get('status') == 'accepted' and status == 200:
            self.fail('RELAY_INCOMPATIBLE_BOTH_ACCEPTED')
        self.assertEqual(status, 409, amendment)
        self.assertEqual(amendment['code'], 'no_complete_assignment')
        self.assertNotIn('receipt', amendment)
        self.assertEqual(self.event('GET', '/amendments', 409, request_id='E1'), amendment)
        sheet = self.review('GET', '/sheets', group_id='G')
        self.assertEqual(sheet['candidates']['A12'], ['P', 'Q'])
        self.assertEqual(sheet['assignment'], {'A10': 'P', 'A12': 'Q'})
        self.assertEqual(self.review('GET', '/decisions', request_id='J10'), original)
        self.decide('J12', 'A12', 'Q')
        published = self.event('POST', '/publications', group_id='G', publication_id='PUB')
        self.assertEqual(published['rows'], [
            {'runner_id': 'P', 'observation_id': 'A10', 'seconds': 10, 'decision_id': 'J10'},
            {'runner_id': 'Q', 'observation_id': 'A12', 'seconds': 12, 'decision_id': 'J12'},
        ])

    def test_v5_reverse_order(self):
        self.ready_group()
        accepted = self.amend()
        rejected = self.decide('J10', 'A10', 'P', 409)
        self.assertEqual(rejected['code'], 'no_complete_assignment')
        self.assertNotIn('receipt', rejected)
        self.assertEqual(self.review('GET', '/decisions', 409, request_id='J10'), rejected)
        alternative = self.decide('J11', 'A10', 'Q')
        self.assertEqual(alternative['receipt'], 'J11')
        self.assertEqual(self.event('GET', '/amendments', request_id='E1'), accepted)

    def test_v5_concurrent_formal_writes_serialize(self):
        self.ready_group()
        self.review('GET', '/sheets', group_id='G')
        start = Barrier(2, timeout=5)

        def write(role, path, **fields):
            start.wait()
            return self.rig.request(role, 'POST', path, group_id='G', **fields)

        with ThreadPoolExecutor(max_workers=2) as executor:
            fixing = executor.submit(write, 'event', '/amendments', request_id='E1',
                                     observation_id='A12', candidates=['P'])
            deciding = executor.submit(write, 'review', '/decisions', request_id='J10',
                                       observation_id='A10', runner_id='P')
            amended, ruled = fixing.result(), deciding.result()
        self.assertEqual(sorted((amended[0], ruled[0])), [200, 409], (amended, ruled))
        sheet = self.review('GET', '/sheets', group_id='G')
        if amended[0] == 200:
            self.assertEqual(sheet['assignment'], {'A10': 'Q', 'A12': 'P'})
            self.assertEqual(sheet['decisions'], [])
            self.decide('replacement', 'A10', 'Q')
            self.decide('J12', 'A12', 'P')
        else:
            self.assertEqual(sheet['assignment'], {'A10': 'P', 'A12': 'Q'})
            self.assertEqual([item['request_id'] for item in sheet['decisions']], ['J10'])
            self.decide('J12', 'A12', 'Q')
        publication = self.event('POST', '/publications', group_id='G', publication_id='RACE')
        self.assertEqual([row['runner_id'] for row in publication['rows']],
                         ['Q', 'P'] if amended[0] == 200 else ['P', 'Q'])

    def test_initial_unmatchable_evidence_remains_available_for_correction(self):
        self.ready_group(candidates=(('P',), ('P',)))
        sheet = self.review('GET', '/sheets', group_id='G')
        self.assertEqual(sheet['status'], 'needs_evidence')
        self.assertIsNone(sheet['assignment'])
        self.decide('J0', 'A10', 'P', 409)
        self.amend(candidates=['Q'])
        fixed = self.review('GET', '/sheets', group_id='G')
        self.assertEqual(fixed['assignment'], {'A10': 'P', 'A12': 'Q'})
        self.assertEqual(fixed['observations'], sheet['observations'])
        self.decide('J10', 'A10', 'P')
        self.decide('J12', 'A12', 'Q')

    def test_v6_pending_before_delivery_can_resume(self):
        self.ready_group()
        gate = self.rig.gate.rules
        gate[('POST', '/internal/amendments')] = 'before'
        pending = self.amend(expected=202)
        self.assertNotIn('receipt', pending)
        self.assertEqual(self.event('GET', '/amendments', 202, request_id='E1'), pending)
        sheet = self.review('GET', '/sheets', group_id='G')
        self.assertEqual(sheet['candidates']['A12'], ['P', 'Q'])
        first = self.decide('J12', 'A12', 'P')
        self.open_group('H', ('R',))
        self.assertEqual(self.observe('H1', 15, ['R'], 'H')['seconds'], 15)
        self.rig.restart('event', 'review')
        handover = self.event('GET', '/handover', group_id='G')
        self.assertEqual(handover['pending'], [pending])
        self.assertEqual(handover['known_amendments'], [])
        self.assertEqual(handover['unresolved'], ['A10'])
        self.assertEqual(self.event('GET', '/amendments', 202, request_id='E1'), pending)
        self.assertEqual(self.amend(candidates=['Q'], expected=409)['code'], 'request_mismatch')
        del gate[('POST', '/internal/amendments')]
        self.assertEqual(self.event('GET', '/amendments', 202, request_id='E1'), pending)
        resolved = self.amend()
        self.assertEqual(resolved['receipt'], 'E1')
        self.assertEqual(self.amend(candidates=['P', 'P']), resolved)
        self.assertEqual(self.review('GET', '/decisions', request_id='J12'), first)
        self.assertEqual(self.decide('J12', 'A12', 'Q', 409)['code'], 'request_mismatch')
        self.decide('J10', 'A10', 'Q')
        self.assertEqual(self.event('GET', '/handover', group_id='G')['pending'], [])

    def test_v6_pending_after_settlement_can_recover_original_outcome(self):
        self.ready_group()
        gate = self.rig.gate.rules
        gate[('POST', '/internal/amendments')] = 'after'
        gate[('GET', '/internal/amendments')] = 'before'
        pending = self.amend(expected=202)
        self.assertNotIn('receipt', pending)
        self.assertEqual(self.event('GET', '/amendments', 202, request_id='E1'), pending)
        sheet = self.review('GET', '/sheets', group_id='G')
        self.assertEqual(sheet['candidates']['A12'], ['P'])
        refused = self.decide('BAD', 'A10', 'P', 409)
        self.assertEqual(refused['code'], 'no_complete_assignment')
        self.assertNotIn('receipt', refused)
        compatible = self.decide('J12', 'A12', 'P')
        self.rig.restart('event', 'review')
        self.assertEqual(self.event('GET', '/handover', group_id='G')['pending'], [pending])
        self.assertEqual(self.amend(candidates=['Q'], expected=409)['code'], 'request_mismatch')
        self.assertEqual(self.event('GET', '/amendments', 202, request_id='E1'), pending)
        del gate[('GET', '/internal/amendments')]
        resolved = self.event('GET', '/amendments', request_id='E1')
        self.assertEqual(resolved, {'request_id': 'E1', 'status': 'accepted', 'receipt': 'E1',
                                    'group_id': 'G', 'observation_id': 'A12', 'candidates': ['P']})
        self.assertEqual(self.amend(), resolved)
        self.assertEqual(self.amend(candidates=['Q'], expected=409)['code'], 'request_mismatch')
        self.assertEqual(self.review('GET', '/decisions', request_id='J12'), compatible)
        self.assertEqual(self.review('GET', '/decisions', 409, request_id='BAD'), refused)
        self.decide('J10', 'A10', 'Q')
        handover = self.event('GET', '/handover', group_id='G')
        self.assertEqual(handover['pending'], [])
        self.assertEqual(handover['known_amendments'], [resolved])
        self.assertEqual(handover['unresolved'], [])

    def test_v6_lost_conflict_reply_has_no_success_receipt(self):
        self.ready_group()
        self.decide('J10', 'A10', 'P')
        self.rig.gate.rules[('POST', '/internal/amendments')] = 'after'
        pending = self.amend(expected=202)
        self.assertNotIn('receipt', pending)
        resolved = self.event('GET', '/amendments', 409, request_id='E1')
        self.assertEqual(resolved['code'], 'no_complete_assignment')
        self.assertNotIn('receipt', resolved)
        self.assertEqual(self.amend(expected=409), resolved)
        self.assertEqual(self.review('GET', '/sheets', group_id='G')['candidates']['A12'], ['P', 'Q'])
        self.decide('J12', 'A12', 'Q')
