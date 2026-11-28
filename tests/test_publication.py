from tests.rig import RelayCase


class PublicationTests(RelayCase):
    def test_v7_partial_refused_then_complete_and_closed(self):
        self.ready_group()
        self.decide('J10', 'A10', 'P')
        incomplete = self.event('POST', '/publications', 409, group_id='G', publication_id='PUB')
        self.assertEqual(incomplete, {'status': 'not_ready', 'code': 'decisions_incomplete',
                                      'missing_observations': ['A12'], 'missing_runners': ['Q']})
        self.event('GET', '/publications', 404, publication_id='PUB')
        self.assertEqual(self.event('GET', '/state', group_id='G')['phase'], 'review')
        self.decide('J12', 'A12', 'Q')
        published = self.event('POST', '/publications', group_id='G', publication_id='PUB')
        self.assertEqual(published, {'group_id': 'G', 'publication_id': 'PUB', 'receipt': 'PUB',
                                     'status': 'published', 'rows': [
            {'observation_id': 'A10', 'seconds': 10, 'runner_id': 'P', 'decision_id': 'J10'},
            {'observation_id': 'A12', 'seconds': 12, 'runner_id': 'Q', 'decision_id': 'J12'},
        ]})
        self.assertEqual(self.event('GET', '/state', group_id='G'),
                         {'group_id': 'G', 'phase': 'closed', 'publication_id': 'PUB'})
        duplicate = self.event('POST', '/publications', 409, group_id='G', publication_id='SECOND')
        self.assertEqual(duplicate['code'], 'group_published')
        self.event('GET', '/publications', 404, publication_id='SECOND')

    def test_v8_same_second_order_and_reopen_without_review(self):
        self.ready_group(seconds=(10, 10))
        self.decide('J12', 'A12', 'P')
        self.decide('J10', 'A10', 'Q')
        published = self.event('POST', '/publications', group_id='G', publication_id='TIE')
        self.assertEqual(published['rows'], [
            {'runner_id': 'Q', 'observation_id': 'A10', 'seconds': 10, 'decision_id': 'J10'},
            {'runner_id': 'P', 'observation_id': 'A12', 'seconds': 10, 'decision_id': 'J12'},
        ])
        self.ready_group('H')
        self.decide('H10', 'A10', 'P', group='H')
        self.decide('H12', 'A12', 'Q', group='H')
        self.rig.restart('event', 'review')
        self.rig.gate.rules[('GET', '/internal/decisions')] = 'after'
        attempted = self.event('POST', '/publications', 503, group_id='H', publication_id='H-PUB')
        self.assertEqual(attempted['code'], 'peer_unavailable')
        self.event('GET', '/publications', 404, publication_id='H-PUB')
        self.assertEqual(self.event('GET', '/state', group_id='G')['phase'], 'closed')
        self.assertEqual(self.event('GET', '/publications', publication_id='TIE'), published)
        self.assertEqual(self.event('POST', '/publications', group_id='G', publication_id='TIE'), published)
        mismatch = self.event('POST', '/publications', 409, group_id='H', publication_id='TIE')
        self.assertEqual(mismatch['code'], 'request_mismatch')
        del self.rig.gate.rules[('GET', '/internal/decisions')]
        self.assertEqual(self.event('POST', '/publications', group_id='H', publication_id='H-PUB')['receipt'],
                         'H-PUB')
