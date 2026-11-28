from dataclasses import dataclass
from json import loads

from operations.contract import Problem, pack
from operations.start import get_timing_window, seal_timing_window
from operations.storage import write_transaction
from roster.freeze import get_frozen_roster
from timing.observations import list_observations


@dataclass(frozen=True)
class Cutoff:
    group_id: str
    observation_ids: tuple[str, ...]


def initialize_cutoffs(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS cutoffs (
            group_id TEXT PRIMARY KEY REFERENCES timing_windows(group_id),
            observation_ids_json TEXT NOT NULL
        )
    ''')


def get_cutoff(database, group_id):
    row = database.execute('SELECT * FROM cutoffs WHERE group_id = ?', (group_id,)).fetchone()
    if row is not None:
        return Cutoff(group_id, tuple(loads(row['observation_ids_json'])))
    return None


def seal_observations(database, group_id):
    with write_transaction(database):
        existing = get_cutoff(database, group_id)
        if existing is not None:
            return existing
        window = get_timing_window(database, group_id)
        if window is None or window.state != 'open':
            raise Problem(409, 'timing_not_open', state='not_ready')
        roster = get_frozen_roster(database, group_id)
        ids = tuple(item.observation_id for item in list_observations(database, group_id))
        if len(ids) != roster.expected:
            raise Problem(409, 'observations_incomplete', state='not_ready',
                          received=len(ids), expected=roster.expected)
        database.execute('INSERT INTO cutoffs VALUES (?, ?)', (group_id, pack(ids)))
        seal_timing_window(database, group_id)
        return Cutoff(group_id, ids)
