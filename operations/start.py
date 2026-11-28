from dataclasses import dataclass

from operations.contract import Problem
from operations.storage import write_transaction
from roster.freeze import get_frozen_roster


@dataclass(frozen=True)
class TimingWindow:
    group_id: str
    state: str


def initialize_timing_windows(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS timing_windows (
            group_id TEXT PRIMARY KEY REFERENCES frozen_rosters(group_id),
            state TEXT NOT NULL CHECK (state IN ('open', 'sealed'))
        )
    ''')


def get_timing_window(database, group_id):
    row = database.execute(
        'SELECT state FROM timing_windows WHERE group_id = ?', (group_id,)
    ).fetchone()
    return TimingWindow(group_id, row['state']) if row else None


def open_timing(database, group_id):
    with write_transaction(database):
        existing = get_timing_window(database, group_id)
        if existing is not None:
            return existing
        if get_frozen_roster(database, group_id) is None:
            raise Problem(409, 'roster_not_sealed', state='not_ready')
        database.execute('INSERT INTO timing_windows VALUES (?, ?)', (group_id, 'open'))
        return TimingWindow(group_id, 'open')


def seal_timing_window(database, group_id):
    database.execute('UPDATE timing_windows SET state = ? WHERE group_id = ?', ('sealed', group_id))
