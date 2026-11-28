from dataclasses import dataclass
import sqlite3

from operations.contract import Problem, require_text
from operations.storage import write_transaction
from roster.groups import ensure_group
from roster.numbers import DisplayNumber


@dataclass(frozen=True)
class RosterEntry:
    runner_id: str
    display_number: str


def initialize_entries(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS roster_entries (
            group_id TEXT NOT NULL REFERENCES roster_groups(group_id),
            runner_id TEXT NOT NULL,
            display_number TEXT NOT NULL,
            PRIMARY KEY (group_id, runner_id)
        )
    ''')


def add_entry(database, group_id, runner_id, display_number):
    entry = RosterEntry(require_text(runner_id, 'runner_id'), DisplayNumber(display_number))
    with write_transaction(database):
        if ensure_group(database, group_id).sealed:
            raise Problem(409, 'roster_sealed')
        try:
            database.execute(
                'INSERT INTO roster_entries VALUES (?, ?, ?)',
                (group_id, entry.runner_id, entry.display_number),
            )
        except sqlite3.IntegrityError as exc:
            raise Problem(409, 'duplicate_runner') from exc
    return entry


def list_entries(database, group_id):
    rows = database.execute('''
        SELECT runner_id, display_number FROM roster_entries
        WHERE group_id = ? ORDER BY runner_id
    ''', (group_id,))
    return tuple(RosterEntry(**dict(row)) for row in rows)
