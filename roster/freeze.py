from dataclasses import asdict, dataclass
from json import loads

from operations.contract import Problem, pack
from operations.storage import write_transaction
from roster.entries import RosterEntry, list_entries
from roster.groups import get_group, mark_roster_sealed


@dataclass(frozen=True)
class FrozenRoster:
    group_id: str
    members: tuple[RosterEntry, ...]
    expected: int

    @property
    def runner_ids(self):
        return tuple(member.runner_id for member in self.members)


def initialize_frozen_rosters(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS frozen_rosters (
            group_id TEXT PRIMARY KEY REFERENCES roster_groups(group_id),
            members_json TEXT NOT NULL,
            expected INTEGER NOT NULL CHECK (expected > 0)
        )
    ''')


def get_frozen_roster(database, group_id):
    row = database.execute('SELECT * FROM frozen_rosters WHERE group_id = ?', (group_id,)).fetchone()
    if row is None:
        return None
    members = tuple(RosterEntry(**member) for member in loads(row['members_json']))
    return FrozenRoster(group_id, members, row['expected'])


def seal_roster(database, group_id):
    with write_transaction(database):
        existing = get_frozen_roster(database, group_id)
        if existing is not None:
            return existing
        if get_group(database, group_id) is None:
            raise Problem(409, 'roster_empty', state='not_ready')
        members = list_entries(database, group_id)
        if not members:
            raise Problem(409, 'roster_empty', state='not_ready')
        database.execute(
            'INSERT INTO frozen_rosters VALUES (?, ?, ?)',
            (group_id, pack([asdict(entry) for entry in members]), len(members)),
        )
        mark_roster_sealed(database, group_id)
        return FrozenRoster(group_id, members, len(members))
