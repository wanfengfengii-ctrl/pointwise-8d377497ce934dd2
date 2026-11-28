from dataclasses import dataclass


@dataclass(frozen=True)
class RosterGroup:
    group_id: str
    sealed: bool


def initialize_groups(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS roster_groups (
            group_id TEXT PRIMARY KEY,
            sealed INTEGER NOT NULL DEFAULT 0 CHECK (sealed IN (0, 1))
        )
    ''')


def get_group(database, group_id):
    row = database.execute(
        'SELECT sealed FROM roster_groups WHERE group_id = ?', (group_id,)
    ).fetchone()
    if row is not None:
        return RosterGroup(group_id, bool(row['sealed']))
    return None


def ensure_group(database, group_id):
    database.execute('INSERT OR IGNORE INTO roster_groups (group_id) VALUES (?)', (group_id,))
    return get_group(database, group_id)


def mark_roster_sealed(database, group_id):
    database.execute('UPDATE roster_groups SET sealed = 1 WHERE group_id = ?', (group_id,))
