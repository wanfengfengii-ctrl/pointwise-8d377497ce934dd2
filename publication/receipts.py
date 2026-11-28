from dataclasses import dataclass


@dataclass(frozen=True)
class PublicationReceipt:
    publication_id: str
    group_id: str


def initialize_publication_receipts(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS publication_receipts (
            publication_id TEXT PRIMARY KEY REFERENCES published_results(publication_id),
            group_id TEXT UNIQUE NOT NULL REFERENCES cutoffs(group_id)
        )
    ''')


def find_publication_receipt(database, publication_id):
    row = database.execute('''
        SELECT * FROM publication_receipts WHERE publication_id = ?
    ''', (publication_id,)).fetchone()
    return PublicationReceipt(**dict(row)) if row is not None else None


def save_publication_receipt(database, publication_id, group_id):
    database.execute('INSERT INTO publication_receipts VALUES (?, ?)', (publication_id, group_id))
