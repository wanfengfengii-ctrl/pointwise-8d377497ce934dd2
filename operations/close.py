from operations.contract import Problem
from publication.receipts import find_publication_receipt


def initialize_closures(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS closures (
            group_id TEXT PRIMARY KEY REFERENCES cutoffs(group_id),
            publication_id TEXT NOT NULL UNIQUE REFERENCES publication_receipts(publication_id)
        )
    ''')


def get_closure(database, group_id):
    row = database.execute('SELECT * FROM closures WHERE group_id = ?', (group_id,)).fetchone()
    return {'state': 'closed', **dict(row)} if row is not None else None


def close_published_group(database, group_id, publication_id):
    receipt = find_publication_receipt(database, publication_id)
    if receipt is None or receipt.group_id != group_id:
        raise Problem(409, 'publication_required', state='not_ready')
    existing = get_closure(database, group_id)
    if existing is not None:
        if existing['publication_id'] != publication_id:
            raise Problem(409, 'group_published', publication_id=existing['publication_id'])
        return existing
    database.execute('INSERT INTO closures VALUES (?, ?)', (group_id, publication_id))
    return get_closure(database, group_id)
