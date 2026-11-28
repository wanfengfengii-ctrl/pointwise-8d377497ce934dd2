from dataclasses import dataclass, replace
from json import loads

from operations.contract import Problem, require_text
from operations.cutoff import get_cutoff
from operations.storage import write_transaction
from review.evidence import assemble_review_evidence
from review.matching import find_complete_assignment
from roster.freeze import get_frozen_roster
from timing.candidates import CandidateSet, normalize_candidates, validate_candidates
from timing.observations import get_observation
from timing.receipts import (
    lookup_amendment_request, record_amendment_result, record_candidate_revision,
    register_amendment_request,
)


@dataclass(frozen=True)
class AmendmentRequest:
    request_id: str
    group_id: str
    observation_id: str
    candidates: CandidateSet

    @classmethod
    def from_payload(cls, payload):
        return cls(
            require_text(payload.get('request_id'), 'request_id'),
            require_text(payload.get('group_id'), 'group_id'),
            require_text(payload.get('observation_id'), 'observation_id'),
            normalize_candidates(payload.get('candidates')),
        )

    def parameters(self):
        return {
            'request_id': self.request_id, 'group_id': self.group_id,
            'observation_id': self.observation_id, 'candidates': list(self.candidates),
        }


def initialize_amendments(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS timing_amendment_requests (
            request_id TEXT PRIMARY KEY,
            group_id TEXT NOT NULL,
            observation_id TEXT NOT NULL,
            candidates_json TEXT NOT NULL,
            FOREIGN KEY (group_id, observation_id) REFERENCES observations(group_id, observation_id)
        )
    ''')
    database.execute('''
        CREATE INDEX IF NOT EXISTS timing_amendments_by_group
        ON timing_amendment_requests (group_id, request_id)
    ''')


def _pending(request):
    return {'request_id': request.request_id, 'group_id': request.group_id,
            'observation_id': request.observation_id, 'status': 'pending'}


def _local_assessment(database, request):
    if get_cutoff(database, request.group_id) is None:
        return None
    evidence = assemble_review_evidence(database, request.group_id)
    proposed = replace(evidence, candidates={**evidence.candidates, request.observation_id: request.candidates})
    if find_complete_assignment(proposed, {}) is None:
        return None
    return {**request.parameters(), 'status': 'accepted', 'receipt': request.request_id}


def _finish(database, request, outcome, *, allow_local=False):
    with write_transaction(database):
        current = lookup_amendment_request(database, request.request_id)
        if current.outcome is not None:
            return current.outcome
        if outcome is None and allow_local:
            outcome = _local_assessment(database, request)
        if outcome is None:
            return _pending(current)
        outcome = dict(outcome)
        outcome.pop('stage', None)
        if outcome['status'] == 'accepted':
            record_candidate_revision(database, request)
        record_amendment_result(database, current.request_id, outcome)
        return outcome


def submit_amendment(database, request, exchange):
    with write_transaction(database):
        registered = lookup_amendment_request(database, request.request_id)
        if registered is None:
            if get_observation(database, request.group_id, request.observation_id) is None:
                raise Problem(404, 'observation_unknown')
            roster = get_frozen_roster(database, request.group_id)
            validate_candidates(request.candidates, roster.runner_ids)
        registered = register_amendment_request(database, request)
        if registered.outcome is not None:
            return registered.outcome
    return _finish(database, request, exchange('POST', request), allow_local=True)


def get_amendment_result(database, request_id, exchange):
    registered = lookup_amendment_request(database, request_id)
    if registered is None:
        raise Problem(404, 'amendment_unknown')
    if registered.outcome is not None:
        return registered.outcome
    request = AmendmentRequest(registered.request_id, registered.group_id,
                               registered.observation_id, registered.candidates)
    return _finish(database, request, exchange('GET', request))


def list_pending_amendments(database, group_id):
    rows = database.execute('''
        SELECT requests.request_id, requests.observation_id
        FROM timing_amendment_requests AS requests
        LEFT JOIN timing_amendment_outcomes AS outcomes USING (request_id)
        WHERE requests.group_id = ? AND outcomes.request_id IS NULL
        ORDER BY requests.request_id
    ''', (group_id,))
    return [{'status': 'pending', 'group_id': group_id, **dict(row)} for row in rows]


def list_known_amendments(database, group_id):
    rows = database.execute('''
        SELECT outcomes.outcome_json
        FROM timing_amendment_requests AS requests
        JOIN timing_amendment_outcomes AS outcomes USING (request_id)
        WHERE requests.group_id = ? ORDER BY requests.request_id
    ''', (group_id,))
    return [loads(row['outcome_json']) for row in rows]
