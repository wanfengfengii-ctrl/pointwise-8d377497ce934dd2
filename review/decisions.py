from dataclasses import asdict, dataclass, replace

from operations.contract import Problem, require_text
from operations.storage import write_transaction
from review.matching import find_complete_assignment
from review.receipts import lookup_decision_receipt, save_decision_receipt
from review.worksets import (
    bindings_compatible_with_uncertain_amendments, ensure_workset, get_workset,
    get_local_revision_request, lookup_amendment_check, save_amendment_check,
    save_local_candidate_revision, workset_exists,
)
from timing.candidates import validate_candidates


@dataclass(frozen=True)
class Decision:
    request_id: str
    group_id: str
    observation_id: str
    runner_id: str

    @classmethod
    def from_payload(cls, payload):
        fields = ('request_id', 'group_id', 'observation_id', 'runner_id')
        return cls(*(require_text(payload.get(field), field) for field in fields))


def initialize_decisions(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS formal_decisions (
            request_id TEXT PRIMARY KEY REFERENCES decision_receipts(request_id),
            group_id TEXT NOT NULL REFERENCES review_worksets(group_id),
            observation_id TEXT NOT NULL,
            runner_id TEXT NOT NULL,
            UNIQUE (group_id, observation_id),
            UNIQUE (group_id, runner_id)
        )
    ''')


def list_formal_decisions(database, group_id):
    rows = database.execute('''
        SELECT * FROM formal_decisions WHERE group_id = ? ORDER BY observation_id
    ''', (group_id,))
    return tuple(Decision(**dict(row)) for row in rows)


def get_decision_result(database, request_id):
    stored = lookup_decision_receipt(database, request_id)
    if stored is None:
        raise Problem(404, 'decision_unknown')
    return stored.outcome


def _bindings(database, group_id):
    return {item.observation_id: item.runner_id for item in list_formal_decisions(database, group_id)}


def submit_decision(database, decision, fetch_evidence):
    previous = lookup_decision_receipt(database, decision.request_id)
    if previous is not None:
        return previous.replay(decision)
    if not workset_exists(database, decision.group_id):
        ensure_workset(database, decision.group_id, fetch_evidence)
    with write_transaction(database):
        previous = lookup_decision_receipt(database, decision.request_id)
        if previous is not None:
            return previous.replay(decision)
        ensure_workset(database, decision.group_id, fetch_evidence, in_transaction=True)
        workset = get_workset(database, decision.group_id)
        evidence = workset.evidence
        if decision.observation_id not in evidence.candidates:
            raise Problem(404, 'observation_unknown')
        if decision.runner_id not in evidence.runner_ids:
            raise Problem(400, 'runner_outside_group')
        bindings = _bindings(database, decision.group_id)
        outcome = asdict(decision)
        if decision.observation_id in bindings:
            outcome.update(status='conflict', code='observation_already_decided')
        else:
            bindings[decision.observation_id] = decision.runner_id
            if (find_complete_assignment(evidence, bindings) is None
                    or not bindings_compatible_with_uncertain_amendments(workset, database, bindings)):
                outcome.update(status='conflict', code='no_complete_assignment')
            else:
                outcome.update(status='accepted', receipt=decision.request_id)
        save_decision_receipt(database, decision, outcome)
        if outcome['status'] == 'accepted':
            database.execute('INSERT INTO formal_decisions VALUES (?, ?, ?, ?)', (
                decision.request_id, decision.group_id, decision.observation_id, decision.runner_id,
            ))
        return outcome


def _replay_amendment(previous, request):
    parameters, outcome = previous
    if parameters != request.parameters():
        raise Problem(409, 'request_mismatch')
    return outcome


def settle_amendment(database, request, fetch_evidence):
    previous = lookup_amendment_check(database, request.request_id)
    if previous is not None:
        return _replay_amendment(previous, request)
    if not workset_exists(database, request.group_id):
        ensure_workset(database, request.group_id, fetch_evidence)
    with write_transaction(database):
        previous = lookup_amendment_check(database, request.request_id)
        if previous is not None:
            return _replay_amendment(previous, request)
        ensure_workset(database, request.group_id, fetch_evidence, in_transaction=True)
        workset = get_workset(database, request.group_id)
        existing_request = get_local_revision_request(
            database, request.group_id, request.observation_id
        )
        evidence = workset.evidence
        if request.observation_id not in evidence.candidates:
            raise Problem(404, 'observation_unknown')
        candidates = validate_candidates(request.candidates, evidence.runner_ids)
        if existing_request is not None and existing_request != request.request_id:
            raise Problem(409, 'request_mismatch')
        bindings = _bindings(database, request.group_id)
        outcome = {**request.parameters(), 'stage': 'candidate_check'}
        proposed = replace(evidence, candidates={**evidence.candidates, request.observation_id: candidates})
        if find_complete_assignment(proposed, bindings) is None:
            outcome.update(status='conflict', code='no_complete_assignment')
        else:
            outcome.update(status='accepted', receipt=request.request_id)
            save_local_candidate_revision(database, request, candidates)
        save_amendment_check(database, request, outcome)
        return outcome


def get_review_amendment_result(database, request_id):
    result = lookup_amendment_check(database, request_id)
    if result is None:
        raise Problem(404, 'amendment_unsettled')
    return result[1]
