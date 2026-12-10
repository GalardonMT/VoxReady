"""Offline SQL/HTTP behavior tests. SQLite does not certify Azure SQL locking."""
from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata
import uuid

from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import master_topics
import user_directory as directory


def identifier():
    return str(uuid.uuid4())


class Cursor:
    def __init__(self, connection):
        self.cursor = connection.cursor()

    def execute(self, sql, *params):
        sql = re.sub(r' WITH \(UPDLOCK,HOLDLOCK\)', '', sql)
        sql = sql.replace('SYSUTCDATETIME()', 'CURRENT_TIMESTAMP')
        if 'OFFSET ? ROWS FETCH NEXT ? ROWS ONLY' in sql:
            sql = sql.replace('OFFSET ? ROWS FETCH NEXT ? ROWS ONLY', 'LIMIT ? OFFSET ?')
            params = (*params[:-2], params[-1], params[-2])
        self.cursor.execute(sql, params)
        return self

    @property
    def description(self):
        return self.cursor.description

    @property
    def rowcount(self):
        return self.cursor.rowcount

    def fetchone(self):
        return self.cursor.fetchone()

    def fetchall(self):
        return self.cursor.fetchall()


@pytest.fixture
def database(monkeypatch):
    monkeypatch.setenv('VOXREADY_ENTRA_IDENTITY_ENABLED', 'false')
    connection = sqlite3.connect(':memory:', check_same_thread=False)
    def normalize(value):
        return ''.join(c for c in unicodedata.normalize('NFD', value.casefold()) if not unicodedata.combining(c))
    connection.create_collation('Latin1_General_100_CI_AI', lambda a, b: (normalize(a) > normalize(b)) - (normalize(a) < normalize(b)))
    connection.executescript("""
        ATTACH DATABASE ':memory:' AS dbo;
        CREATE TABLE dbo.app_user (
            id TEXT PRIMARY KEY, client_id TEXT, display_name TEXT, email TEXT,
            role TEXT, created_at TEXT, updated_at TEXT, preferred_language TEXT,
            is_deleted INTEGER DEFAULT 0, account_status TEXT DEFAULT 'active');
        CREATE TABLE dbo.client (id TEXT PRIMARY KEY, name TEXT, status TEXT, is_deleted INTEGER DEFAULT 0);
        CREATE TABLE dbo.entra_identity (user_id TEXT);
        CREATE TABLE dbo.legacy_access_profile (user_id TEXT);
        CREATE TABLE dbo.pending_access (display_name TEXT, used_at TEXT);
        INSERT INTO dbo.client VALUES ('company-a','Empresa A','active',0);
        INSERT INTO dbo.client VALUES ('company-b','Empresa B','suspended',0);
    """)
    yield connection
    connection.close()


def add_user(database, name, *, role='spokesperson', client='company-a', binding='entra_identity',
             status='active', deleted=0, created='2026-01-01T00:00:00Z', email=None):
    user_id = identifier()
    database.execute("""INSERT INTO dbo.app_user
        (id,client_id,display_name,email,role,created_at,account_status,is_deleted)
        VALUES(?,?,?,?,?,?,?,?)""", (user_id, client, name, email or name + '@example.invalid', role, created, status, deleted))
    if binding:
        database.execute(f'INSERT INTO dbo.{binding} VALUES (?)', (user_id,))
    database.commit()
    return user_id


def test_only_activated_accounts_including_suspended_and_legacy(database):
    active = add_user(database, 'Activa')
    suspended = add_user(database, 'Suspendida', status='suspended')
    legacy = add_user(database, 'Legada', binding='legacy_access_profile')
    company_suspended = add_user(database, 'Otra', client='company-b')
    add_user(database, 'Sin verificar', binding=None)
    add_user(database, 'Eliminada', deleted=1)
    database.execute("INSERT INTO dbo.pending_access VALUES ('Invitación',NULL)")
    result = directory.list_users(Cursor(database))
    assert {item['id'] for item in result['items']} == {active, suspended, legacy, company_suspended}
    states = {item['id']: item for item in result['items']}
    assert states[suspended]['status'] == 'suspended'
    assert states[company_suspended]['status'] == 'suspended'
    assert states[company_suspended]['accountStatus'] == 'active'


def test_filters_apply_before_pagination_and_order_uses_creation(database):
    for number in range(23):
        add_user(database, f'Vocero {number:02}', created=f'2026-01-{number + 1:02}T00:00:00Z')
    add_user(database, 'Administrador', role='client_admin')
    cursor = Cursor(database)
    first = directory.list_users(cursor, role='spokesperson')
    second = directory.list_users(cursor, role='spokesperson', page=2)
    last = directory.list_users(cursor, role='spokesperson', page=99)
    assert (first['total'], first['pageSize'], first['totalPages']) == (23, 10, 3)
    assert len(first['items']) == len(second['items']) == 10
    assert len(last['items']) == 3 and last['page'] == 3
    assert not {u['id'] for u in first['items']} & {u['id'] for u in second['items']}
    assert directory.list_users(cursor, role='spokesperson', order='created_desc')['items'][0]['displayName'] == 'Vocero 22'
    assert directory.list_users(cursor, role='spokesperson', order='created_asc')['items'][0]['displayName'] == 'Vocero 00'
    assert directory.list_users(cursor, role='spokesperson', order='name_desc')['items'][0]['displayName'] == 'Vocero 22'
    assert directory.list_users(cursor, query='VOCERO 19', role='spokesperson')['total'] == 1
    assert directory.list_users(cursor, query='19@example.invalid')['total'] == 1
    assert directory.list_users(cursor, query='no coincide', page=9)['page'] == 1


@pytest.mark.parametrize('query', ['%', '_', '[', '~'])
def test_search_treats_wildcards_as_literal_characters(database, query):
    add_user(database, 'Normal')
    person = add_user(database, 'Persona' + query)
    assert [item['id'] for item in directory.list_users(Cursor(database), query=query)['items']] == [person]


@pytest.fixture
def api(database):
    @contextmanager
    def db():
        try:
            yield Cursor(database)
            database.commit()
        except Exception:
            database.rollback()
            raise

    def authenticate(authorization: str = Header(None)):
        if authorization is None:
            raise HTTPException(401, 'Se requiere autenticación.')
        claims = {'oid': authorization.removeprefix('Bearer ')}
        with db() as cursor:
            profile = master_topics.resolve_user(cursor, claims, allow_unassigned_master=True)
            directory.require_active_account(cursor, profile)
            master_topics.require_active_company(cursor, profile)
        return claims

    app = FastAPI()
    app.include_router(directory.create_router(verify_token=authenticate, database_factory=db))
    return TestClient(app)


def headers(user_id):
    return {'Authorization': 'Bearer ' + user_id}


def test_admin_is_read_only_and_cannot_choose_another_company(database, api):
    admin = add_user(database, 'Admin', role='client_admin')
    own = add_user(database, 'Propio', status='suspended')
    other = add_user(database, 'Ajeno', client='company-b')
    add_user(database, 'Maestro', role='master_config', client=None)
    response = api.get('/api/client/users?clientId=company-b&role=master_config', headers=headers(admin))
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert [item['id'] for item in response.json()['items']] == [own]
    assert api.get('/api/master/users', headers=headers(admin)).status_code == 403
    for target in (own, other):
        assert api.patch(f'/api/master/users/{target}/status', json={'status': 'active'}, headers=headers(admin)).status_code == 403
    assert database.execute('SELECT account_status FROM dbo.app_user WHERE id=?', (own,)).fetchone()[0] == 'suspended'


def test_master_suspension_blocks_existing_session_and_reactivation_restores_it(database, api):
    master = add_user(database, 'Maestro', role='master_config', client=None)
    admin = add_user(database, 'Admin', role='client_admin')
    session = headers(admin)
    assert api.get('/api/client/users', headers=session).status_code == 200
    endpoint = f'/api/master/users/{admin}/status'
    assert api.patch(endpoint, json={'status': 'suspended'}, headers=headers(master)).status_code == 200
    blocked = api.get('/api/client/users', headers=session)
    assert blocked.status_code == 403
    assert blocked.headers['X-VoxReady-Access-Blocked'] == 'account'
    assert api.get('/api/master/users', headers=headers(master)).json()['total'] == 2
    assert api.patch(endpoint, json={'status': 'active'}, headers=headers(master)).status_code == 200
    assert api.get('/api/client/users', headers=session).status_code == 200


def test_master_accounts_cannot_be_suspended_and_company_status_is_independent(database, api):
    master = add_user(database, 'Maestro', role='master_config', client=None)
    admin = add_user(database, 'Admin', role='client_admin', client='company-b', status='suspended')
    for status in ('active', 'suspended'):
        assert api.patch(f'/api/master/users/{master}/status', json={'status': status}, headers=headers(master)).status_code == 403
    assert api.patch(f'/api/master/users/{admin}/status', json={'status': 'active'}, headers=headers(master)).status_code == 200
    response = api.get('/api/client/users', headers=headers(admin))
    assert response.status_code == 403 and response.headers['X-VoxReady-Access-Blocked'] == 'company'


def test_route_validation_and_unknown_or_unverified_targets(database, api):
    master = add_user(database, 'Maestro', role='master_config', client=None)
    speaker = add_user(database, 'Vocero')
    unverified = add_user(database, 'Pendiente', binding=None)
    assert api.get('/api/master/users').status_code == 401
    assert api.get('/api/client/users', headers=headers(speaker)).status_code == 403
    assert api.get('/api/master/users', headers=headers(speaker)).status_code == 403
    for query in ('page=0', 'role=other', 'order=arbitrary_sql', 'query=' + 'x' * 256):
        assert api.get('/api/master/users?' + query, headers=headers(master)).status_code == 422
    for target in (identifier(), unverified):
        assert api.patch(f'/api/master/users/{target}/status', json={'status': 'suspended'}, headers=headers(master)).status_code == 404
    assert api.patch(f'/api/master/users/{speaker}/status', json={'status': 'deleted'}, headers=headers(master)).status_code == 422
