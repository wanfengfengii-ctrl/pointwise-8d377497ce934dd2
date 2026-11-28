from dataclasses import dataclass
from json import loads

from operations.contract import Problem, pack
from timing.candidates import CandidateSet


@dataclass(frozen=True)
class AmendmentReceipt:
    request_id: str
    group_id: str
    observation_id: str
    candidates: CandidateSet
    outcome: dict | None

    def check_parameters(self, request):
        if (self.group_id, self.observation_id, self.candidates) != (
            request.group_id, request.observation_id, request.candidates
        ):
            raise Problem(409, 'request_mismatch')


def initialize_timing_receipts(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS timing_amendment_outcomes (
            request_id TEXT PRIMARY KEY REFERENCES timing_amendment_requests(request_id),
            outcome_json TEXT NOT NULL
        )
    ''')
    database.execute('''
        CREATE TABLE IF NOT EXISTS timing_candidate_revisions (
            group_id TEXT NOT NULL,
            observation_id TEXT NOT NULL,
            candidates_json TEXT NOT NULL,
            PRIMARY KEY (group_id, observation_id),
            FOREIGN KEY (group_id, observation_id) REFERENCES observations(group_id, observation_id)
        )
    ''')


def lookup_amendment_request(database, request_id):
    row = database.execute('''
        SELECT requests.*, outcomes.outcome_json
        FROM timing_amendment_requests AS requests
        LEFT JOIN timing_amendment_outcomes AS outcomes USING (request_id)
        WHERE requests.request_id = ?
    ''', (request_id,)).fetchone()
    if row is None:
        return None
    return AmendmentReceipt(
        request_id, row['group_id'], row['observation_id'], tuple(loads(row['candidates_json'])),
        loads(row['outcome_json']) if row['outcome_json'] is not None else None,
    )


def register_amendment_request(database, request):
    existing = lookup_amendment_request(database, request.request_id)
    if existing is not None:
        existing.check_parameters(request)
        return existing
    database.execute('INSERT INTO timing_amendment_requests VALUES (?, ?, ?, ?)', (
        request.request_id, request.group_id, request.observation_id, pack(request.candidates),
    ))
    return AmendmentReceipt(request.request_id, request.group_id, request.observation_id,
                            request.candidates, None)


def record_amendment_result(database, request_id, outcome):
    database.execute('INSERT INTO timing_amendment_outcomes VALUES (?, ?)', (request_id, pack(outcome)))


def read_candidate_revisions(database, group_id):
    rows = database.execute('''
        SELECT observation_id, candidates_json FROM timing_candidate_revisions WHERE group_id = ?
    ''', (group_id,))
    return {row['observation_id']: tuple(loads(row['candidates_json'])) for row in rows}


def record_candidate_revision(database, request):
    database.execute('''
        INSERT INTO timing_candidate_revisions VALUES (?, ?, ?)
        ON CONFLICT (group_id, observation_id) DO UPDATE SET candidates_json = excluded.candidates_json
    ''', (request.group_id, request.observation_id, pack(request.candidates)))
