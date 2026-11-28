from dataclasses import dataclass
from json import loads

from operations.contract import Problem, pack


@dataclass(frozen=True)
class DecisionReceipt:
    request_id: str
    group_id: str
    observation_id: str
    runner_id: str
    outcome: dict

    def replay(self, decision):
        if (self.group_id, self.observation_id, self.runner_id) != (
            decision.group_id, decision.observation_id, decision.runner_id
        ):
            raise Problem(409, 'request_mismatch')
        return self.outcome


def initialize_review_receipts(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS decision_receipts (
            request_id TEXT PRIMARY KEY,
            group_id TEXT NOT NULL REFERENCES review_worksets(group_id),
            observation_id TEXT NOT NULL,
            runner_id TEXT NOT NULL,
            outcome_json TEXT NOT NULL
        )
    ''')


def lookup_decision_receipt(database, request_id):
    row = database.execute('SELECT * FROM decision_receipts WHERE request_id = ?', (request_id,)).fetchone()
    if row is None:
        return None
    return DecisionReceipt(request_id, row['group_id'], row['observation_id'], row['runner_id'],
                           loads(row['outcome_json']))


def save_decision_receipt(database, decision, outcome):
    database.execute('INSERT INTO decision_receipts VALUES (?, ?, ?, ?, ?)', (
        decision.request_id, decision.group_id, decision.observation_id,
        decision.runner_id, pack(outcome),
    ))
