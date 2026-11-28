from dataclasses import asdict, dataclass, replace
from itertools import combinations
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
    baseline_evidence: ReviewEvidence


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
    database.execute('''
        CREATE TABLE IF NOT EXISTS review_candidate_revisions (
            group_id TEXT NOT NULL,
            observation_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            candidates_json TEXT NOT NULL,
            PRIMARY KEY (group_id, observation_id),
            FOREIGN KEY (group_id) REFERENCES review_worksets(group_id)
        )
    ''')


def workset_exists(database, group_id):
    return database.execute(
        'SELECT 1 FROM review_worksets WHERE group_id = ?', (group_id,)
    ).fetchone() is not None


def ensure_workset(database, group_id, fetch_evidence, *, refresh=True, in_transaction=False):
    known = workset_exists(database, group_id)
    if known and not refresh:
        return
    observed = ReviewEvidence.from_payload(fetch_evidence(group_id))
    if observed.group_id != group_id:
        raise Problem(409, 'evidence_inconsistent')

    def store():
        database.execute('INSERT OR IGNORE INTO review_worksets VALUES (?, ?)', (
            group_id, pack(observed.original_payload(include_candidate_snapshot=False)),
        ))
        database.execute('''
            INSERT INTO timing_evidence_mirror VALUES (?, ?)
            ON CONFLICT (group_id) DO UPDATE SET snapshot_json = excluded.snapshot_json
        ''', (group_id, pack(observed.candidates)))

    if in_transaction:
        store()
    else:
        with write_transaction(database):
            store()


def _candidate_snapshot(database, group_id):
    row = database.execute('''
        SELECT snapshot_json FROM timing_evidence_mirror WHERE group_id = ?
    ''', (group_id,)).fetchone()
    if row is None:
        return None
    return {oid: tuple(items) for oid, items in loads(row['snapshot_json']).items()}


def _read_local_revisions(database, group_id):
    rows = database.execute('''
        SELECT observation_id, request_id, candidates_json
        FROM review_candidate_revisions
        WHERE group_id = ?
        ORDER BY observation_id
    ''', (group_id,))
    return [
        (row['observation_id'], row['request_id'], tuple(loads(row['candidates_json'])))
        for row in rows
    ]


def get_workset(database, group_id):
    row = database.execute('SELECT * FROM review_worksets WHERE group_id = ?', (group_id,)).fetchone()
    if row is None:
        return None
    original = ReviewEvidence.from_payload(loads(row['original_evidence_json']))
    baseline_candidates = _candidate_snapshot(database, group_id)
    if baseline_candidates is None:
        baseline_candidates = original.candidates
    baseline = replace(original, candidates=baseline_candidates)
    candidates = dict(baseline.candidates)
    for observation_id, _request_id, revised_candidates in _read_local_revisions(database, group_id):
        candidates[observation_id] = revised_candidates
    return ReviewWorkset(group_id, replace(original, candidates=candidates), baseline)


def save_local_candidate_revision(database, request, candidates):
    database.execute('''
        INSERT INTO review_candidate_revisions VALUES (?, ?, ?, ?)
        ON CONFLICT (group_id, observation_id) DO UPDATE SET
            request_id = excluded.request_id,
            candidates_json = excluded.candidates_json
    ''', (request.group_id, request.observation_id, request.request_id, pack(candidates)))


def get_local_revision_request(database, group_id, observation_id):
    row = database.execute('''
        SELECT request_id FROM review_candidate_revisions
        WHERE group_id = ? AND observation_id = ?
    ''', (group_id, observation_id)).fetchone()
    return None if row is None else row['request_id']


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


def _local_revisions_not_in_baseline(database, group_id, baseline_candidates):
    return [
        (observation_id, candidates)
        for observation_id, _request_id, candidates in _read_local_revisions(database, group_id)
        if baseline_candidates.get(observation_id) != candidates
    ]


def _candidate_variants(base_candidates, uncertain_revisions):
    for size in range(len(uncertain_revisions) + 1):
        for selected in combinations(uncertain_revisions, size):
            candidates = dict(base_candidates)
            for observation_id, revised_candidates in selected:
                candidates[observation_id] = revised_candidates
            yield candidates


def bindings_compatible_with_uncertain_amendments(workset, database, bindings):
    uncertain = _local_revisions_not_in_baseline(
        database, workset.group_id, workset.baseline_evidence.candidates
    )
    for candidates in _candidate_variants(workset.baseline_evidence.candidates, uncertain):
        candidate_evidence = replace(workset.baseline_evidence, candidates=candidates)
        if find_complete_assignment(candidate_evidence, bindings) is None:
            return False
    return True
