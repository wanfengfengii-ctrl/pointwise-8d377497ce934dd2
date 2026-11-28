from dataclasses import asdict
from json import loads

from operations.close import close_published_group, get_closure
from operations.contract import Problem, pack
from operations.cutoff import get_cutoff
from operations.storage import write_transaction
from publication.provenance import build_result_row
from publication.readiness import check_publication_readiness
from publication.receipts import find_publication_receipt, save_publication_receipt


def initialize_results(database):
    database.execute('''
        CREATE TABLE IF NOT EXISTS published_results (
            publication_id TEXT PRIMARY KEY,
            group_id TEXT UNIQUE NOT NULL REFERENCES cutoffs(group_id),
            rows_json TEXT NOT NULL
        )
    ''')


def read_published_results(database, publication_id):
    row = database.execute('''
        SELECT receipts.group_id, results.rows_json
        FROM publication_receipts AS receipts
        JOIN published_results AS results USING (publication_id, group_id)
        WHERE receipts.publication_id = ?
    ''', (publication_id,)).fetchone()
    if row is None:
        raise Problem(404, 'publication_unknown')
    return {'status': 'published', 'publication_id': publication_id, 'receipt': publication_id,
            'group_id': row['group_id'], 'rows': loads(row['rows_json'])}


def _existing_publication(database, group_id, publication_id):
    receipt = find_publication_receipt(database, publication_id)
    if receipt is not None:
        if receipt.group_id != group_id:
            raise Problem(409, 'request_mismatch')
        return read_published_results(database, publication_id)
    closed = get_closure(database, group_id)
    if closed is not None:
        if closed['publication_id'] == publication_id:
            return read_published_results(database, publication_id)
        raise Problem(409, 'group_published', publication_id=closed['publication_id'])
    return None


def publish_results(database, group_id, publication_id, load_decisions):
    existing = _existing_publication(database, group_id, publication_id)
    if existing is not None:
        return existing
    if get_cutoff(database, group_id) is None:
        raise Problem(409, 'cutoff_required', state='not_ready')
    decisions = load_decisions(group_id)
    with write_transaction(database):
        existing = _existing_publication(database, group_id, publication_id)
        if existing is not None:
            return existing
        readiness = check_publication_readiness(database, group_id, decisions)
        if not readiness.ready:
            raise Problem(409, 'decisions_incomplete', state='not_ready',
                          missing_observations=readiness.missing_observations,
                          missing_runners=readiness.missing_runners)
        rows = [build_result_row(database, group_id, decision) for decision in readiness.decisions]
        rows.sort(key=lambda row: (row.seconds, row.observation_id))
        database.execute('INSERT INTO published_results VALUES (?, ?, ?)', (
            publication_id, group_id, pack([asdict(row) for row in rows]),
        ))
        save_publication_receipt(database, publication_id, group_id)
        close_published_group(database, group_id, publication_id)
        return read_published_results(database, publication_id)
