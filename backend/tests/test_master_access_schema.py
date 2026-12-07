"""Migration guard and read-only checks; no connection to Azure."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import prepare_master_access as migration


class Cursor:
    def __init__(self, defect=None):
        self.defect = defect
        self.statements = []

    def execute(self, sql, *parameters):
        self.statements.append(sql)
        self.sql = sql
        return self

    def fetchall(self):
        if 'sys.columns' in self.sql:
            columns = 'id display_name created_by created_at updated_at token_hash expires_at generation used_at completed_user_id'.split()
            return [(column,) for column in columns if not (self.defect == 'column' and column == 'completed_user_id')]
        constraints = 'PK_master_access FK_master_access_creator FK_master_access_completed CK_master_access_name CK_master_access_token CK_master_access_completion'.split()
        return [(name,) for name in constraints if not (self.defect == 'constraint' and name == 'CK_master_access_token')]

    def fetchone(self):
        if self.sql == 'SELECT DB_NAME()':
            return ('another-database',)
        return None if self.defect == 'index' else (1,)


def test_schema_verification_only_reads_metadata():
    cursor = Cursor()
    migration.verify(cursor)
    assert all(statement.startswith('SELECT') for statement in cursor.statements)


@pytest.mark.parametrize('defect', ['column', 'constraint', 'index'])
def test_incomplete_schema_cannot_be_reported_ready(defect):
    with pytest.raises(ValueError):
        migration.verify(Cursor(defect))


def test_applying_requires_an_explicit_database_before_connecting(monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['prepare_master_access.py', '--apply'])
    monkeypatch.setattr(migration.pyodbc, 'connect', lambda *a, **k: pytest.fail('Must not connect'))
    with pytest.raises(SystemExit):
        migration.main()


def test_wrong_database_is_rejected_before_any_ddl(monkeypatch):
    cursor = Cursor()
    class Connection:
        def cursor(self): return cursor
        def rollback(self): pass
        def close(self): pass
    monkeypatch.setattr(sys, 'argv', ['prepare_master_access.py', '--apply', '--expected-database', 'expected'])
    monkeypatch.setenv('SQL_CONNECTION_STRING', 'offline-only')
    monkeypatch.setattr(migration.pyodbc, 'connect', lambda *a, **k: Connection())
    with pytest.raises(ValueError, match='destino confirmado'):
        migration.main()
    assert cursor.statements == ['SELECT DB_NAME()']


def transaction_connections(monkeypatch, *, defect=None, lose_commit=False):
    """Model SQL Server nesting: an inner commit does not persist DDL."""
    state = {'persisted': False}
    connections = []

    class TransactionCursor(Cursor):
        def __init__(self, connection):
            super().__init__(defect)
            self.connection = connection

        def execute(self, sql, *parameters):
            super().execute(sql, *parameters)
            connection = self.connection
            if not connection.autocommit and connection.depth == 0:
                connection.depth = 1  # ODBC starts the transaction implicitly.
            if sql == 'BEGIN TRANSACTION':
                connection.depth += 1
            if 'CREATE TABLE dbo.master_access' in sql:
                connection.depth += 1  # Canonical SQL BEGIN / COMMIT pair.
                connection.pending = True
                connection.depth -= 1
            return self

        def fetchall(self):
            return super().fetchall() if state['persisted'] or self.connection.pending else []

        def fetchone(self):
            return ('expected',) if self.sql == 'SELECT DB_NAME()' else super().fetchone()

        def nextset(self):
            return False

    class Connection:
        def __init__(self, autocommit):
            self.autocommit = autocommit
            self.depth = 0
            self.pending = False
            self.closed = False
            self.instance = TransactionCursor(self)

        def cursor(self):
            return self.instance

        def commit(self):
            self.depth -= 1
            if self.depth == 0:
                state['persisted'] = self.pending and not lose_commit
                self.pending = False

        def rollback(self):
            self.pending = False
            self.depth = 0

        def close(self):
            self.rollback()
            self.closed = True

    def connect(*args, autocommit, **kwargs):
        assert not connections or connections[-1].closed
        connection = Connection(autocommit)
        connections.append(connection)
        return connection

    monkeypatch.setattr(sys, 'argv', ['prepare_master_access.py', '--apply', '--expected-database', 'expected'])
    monkeypatch.setenv('SQL_CONNECTION_STRING', 'offline-only')
    monkeypatch.setattr(migration.pyodbc, 'connect', connect)
    return state, connections


def test_apply_persists_after_close_and_verifies_through_a_new_connection(monkeypatch, capsys):
    state, connections = transaction_connections(monkeypatch)
    migration.main()
    assert state['persisted'] is True
    assert len(connections) == 2
    assert all(connection.closed for connection in connections)
    assert connections[1].autocommit is True
    assert all(sql.startswith('SELECT') for sql in connections[1].instance.statements)
    assert capsys.readouterr().out == 'MASTER_ACCESS_SCHEMA_OK\n'


def test_invalid_schema_rolls_back_before_reporting_success(monkeypatch, capsys):
    state, connections = transaction_connections(monkeypatch, defect='index')
    with pytest.raises(ValueError, match='índice único'):
        migration.main()
    assert state['persisted'] is False
    assert all(connection.closed for connection in connections)
    assert capsys.readouterr().out == ''


def test_uncommitted_schema_never_reports_success(monkeypatch, capsys):
    state, connections = transaction_connections(monkeypatch, lose_commit=True)
    with pytest.raises(ValueError, match='Falta el esquema'):
        migration.main()
    assert state['persisted'] is False
    assert len(connections) == 2
    assert all(connection.closed for connection in connections)
    assert capsys.readouterr().out == ''
