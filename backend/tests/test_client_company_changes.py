"""Focused tests for company access and duplicate-name checks."""
from pathlib import Path
import sys
import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import client_store
import master_topics
import pending_access


class Cursor:
    def __init__(self, rows):
        self.rows = iter(rows)
        self.statements = []

    def execute(self, sql, *args):
        self.statements.append((sql, args))
        return self

    def fetchone(self):
        return next(self.rows)


def test_duplicate_company_rejected_before_insert():
    cursor = Cursor([('existing',)])
    with pytest.raises(HTTPException) as exc:
        client_store.create_client(cursor, 'Empresa', 'active')
    assert exc.value.status_code == 409
    assert len(cursor.statements) == 1


def test_duplicate_spokesperson_rejected_before_invitation_insert():
    cursor = Cursor([('company', 'Empresa'), ('existing',)])
    payload = pending_access.PendingAccessRequest(role='spokesperson', displayName='Vocero')
    with pytest.raises(HTTPException) as exc:
        pending_access.create_access(cursor, 'company', payload, 'master')
    assert exc.value.status_code == 409
    assert not any('INSERT INTO' in sql for sql, _ in cursor.statements)


@pytest.mark.parametrize('state,deleted', [('suspended', False), ('active', True)])
def test_spokesperson_company_rechecked(state, deleted):
    cursor = Cursor([(state, deleted)])
    with pytest.raises(HTTPException) as exc:
        master_topics.require_active_company(cursor, {'role': 'spokesperson', 'client_id': 'company'})
    assert exc.value.status_code == 403
    assert exc.value.headers['X-VoxReady-Access-Blocked'] == 'company'
