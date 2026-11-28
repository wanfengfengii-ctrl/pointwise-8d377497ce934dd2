from dataclasses import asdict, dataclass, replace
from json import loads

from operations.contract import Problem, pack
from operations.storage import write_transaction
from review.evidence import ReviewEvidence
from review.matching import find_complete_assignment
from roster.numbers import format_runner_label


@dataclass(frozen=True)
class ReviewWorkset:
    group_id: str
    evidence: ReviewEvidence


def initialize_worksets(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS review_worksets (
            group_id TEXT PRIMARY KEY,
            original_evidence_json TEXT NOT NULL
        )
    ''')
    database.execute('''
        CREATE TABLE IF NOT EXISTS timing_evidence_mirror (
            group_id TEXT PRIMARY KEY REFERENCES review_worksets(group_id),
            snapshot_json TEXT NOT NULL
        )
    ''')
    database.execute('''
        CREATE TABLE IF NOT EXISTS review_amendment_checks (
            request_id TEXT PRIMARY KEY,
            group_id TEXT NOT NULL REFERENCES review_worksets(group_id),
            parameters_json TEXT NOT NULL,
            outcome_json TEXT NOT NULL
        )
    ''')


def ensure_workset(database, group_id, fetch_evidence, *, refresh=True):
    known = database.execute('SELECT 1 FROM review_worksets WHERE group_id = ?', (group_id,)).fetchone()
    if known and not refresh:
        return
    observed = ReviewEvidence.from_payload(fetch_evidence(group_id))
    if observed.group_id != group_id:
        raise Problem(409, 'evidence_inconsistent')
    with write_transaction(database):
        database.execute('INSERT OR IGNORE INTO review_worksets VALUES (?, ?)', (
            group_id, pack(observed.original_payload(include_candidate_snapshot=False)),
        ))
        database.execute('''
            INSERT INTO timing_evidence_mirror VALUES (?, ?)
            ON CONFLICT (group_id) DO UPDATE SET snapshot_json = excluded.snapshot_json
        ''', (group_id, pack(observed.candidates)))


def get_workset(database, group_id):
    row = database.execute('SELECT * FROM review_worksets WHERE group_id = ?', (group_id,)).fetchone()
    if row is None:
        return None
    evidence = ReviewEvidence.from_payload(loads(row['original_evidence_json']))
    mirror = database.execute('''
        SELECT snapshot_json FROM timing_evidence_mirror WHERE group_id = ?
    ''', (group_id,)).fetchone()
    if mirror is not None:
        candidates = {oid: tuple(items) for oid, items in loads(mirror['snapshot_json']).items()}
        evidence = replace(evidence, candidates=candidates)
    return ReviewWorkset(group_id, evidence)


def list_unresolved_observations(workset, bindings):
    return sorted(workset.evidence.candidates.keys() - bindings.keys())


def build_review_sheet(workset, decisions):
    evidence = workset.evidence
    bindings = {decision.observation_id: decision.runner_id for decision in decisions}
    example = find_complete_assignment(evidence, bindings)
    return {
        **evidence.original_payload(include_candidate_snapshot=False),
        'status': 'ready' if example is not None else 'needs_evidence',
        'labels': {
            member.runner_id: format_runner_label(member.runner_id, member.display_number)
            for member in evidence.members
        },
        'candidates': evidence.candidates, 'assignment': example,
        'decisions': [asdict(decision) for decision in decisions],
        'unresolved': list_unresolved_observations(workset, bindings),
    }


def lookup_amendment_check(database, request_id):
    row = database.execute('''
        SELECT parameters_json, outcome_json FROM review_amendment_checks WHERE request_id = ?
    ''', (request_id,)).fetchone()
    if row is None:
        return None
    return loads(row['parameters_json']), loads(row['outcome_json'])


def save_amendment_check(database, request, outcome):
    database.execute('INSERT INTO review_amendment_checks VALUES (?, ?, ?, ?)', (
        request.request_id, request.group_id, pack(request.parameters()), pack(outcome),
    ))
