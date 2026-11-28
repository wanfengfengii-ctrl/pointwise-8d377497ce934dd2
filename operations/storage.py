from contextlib import contextmanager
import sqlite3


def open_database(path):
    database = sqlite3.connect(path, isolation_level=None, timeout=10)
    database.row_factory = sqlite3.Row
    database.execute('PRAGMA foreign_keys = ON')
    return database


@contextmanager
def _transaction(database, begin):
    database.execute(begin)
    try:
        yield
        database.commit()
    except BaseException:
        database.rollback()
        raise


def write_transaction(database):
    return _transaction(database, 'BEGIN IMMEDIATE')


def read_transaction(database):
    return _transaction(database, 'BEGIN')
