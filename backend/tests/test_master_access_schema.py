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
