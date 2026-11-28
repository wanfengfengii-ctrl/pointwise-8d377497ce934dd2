from dataclasses import dataclass
from json import loads

from operations.contract import Problem, pack, require_integer
from operations.start import get_timing_window
from operations.storage import write_transaction
from roster.freeze import get_frozen_roster
from timing.candidates import CandidateSet, normalize_candidates, validate_candidates


@dataclass(frozen=True)
class Observation:
    group_id: str
    observation_id: str
    seconds: int
    candidates: CandidateSet


def initialize_observations(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS observations (
            group_id TEXT NOT NULL REFERENCES timing_windows(group_id),
            observation_id TEXT NOT NULL,
            seconds_text TEXT NOT NULL,
            candidates_json TEXT NOT NULL,
            PRIMARY KEY (group_id, observation_id)
        )
    ''')


def _observation(row):
    return Observation(
        row['group_id'], row['observation_id'], int(row['seconds_text']),
        tuple(loads(row['candidates_json'])),
    )


def get_observation(database, group_id, observation_id):
    row = database.execute('''
        SELECT * FROM observations WHERE group_id = ? AND observation_id = ?
    ''', (group_id, observation_id)).fetchone()
    return _observation(row) if row is not None else None


def list_observations(database, group_id):
    rows = database.execute('''
        SELECT * FROM observations WHERE group_id = ? ORDER BY observation_id
    ''', (group_id,))
    return tuple(_observation(row) for row in rows)


def record_observation(database, group_id, observation_id, seconds, candidates):
    proposed = Observation(
        group_id, observation_id, require_integer(seconds, 'seconds'), normalize_candidates(candidates)
    )
    with write_transaction(database):
        existing = get_observation(database, group_id, observation_id)
        if existing is not None:
            if existing != proposed:
                raise Problem(409, 'observation_mismatch')
            return existing
        window = get_timing_window(database, group_id)
        if window is None or window.state != 'open':
            raise Problem(409, 'timing_not_open', state='not_ready')
        roster = get_frozen_roster(database, group_id)
        validate_candidates(proposed.candidates, roster.runner_ids)
        received = database.execute(
            'SELECT count(*) FROM observations WHERE group_id = ?', (group_id,)
        ).fetchone()[0]
        if received >= roster.expected:
            raise Problem(409, 'observation_capacity', expected=roster.expected)
        database.execute('INSERT INTO observations VALUES (?, ?, ?, ?)', (
            group_id, observation_id, str(proposed.seconds), pack(proposed.candidates),
        ))
        return proposed
