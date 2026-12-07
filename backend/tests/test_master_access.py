"""HTTP and transaction tests offline; SQLite does not emulate Azure SQL locking."""
from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3
import sys
import uuid

import pyodbc
import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import entra_access as entra
import pending_access as pending
import master_topics as store


class Cursor:
    def __init__(self, connection):
        self.connection = connection
        self.cursor = connection.cursor()

    def execute(self, sql, *parameters):
        if sql.startswith("SELECT COL_LENGTH('dbo.master_access'"):
            sql = "SELECT 16 WHERE EXISTS (SELECT 1 FROM dbo.sqlite_master WHERE name='master_access')"
        elif sql.lstrip().startswith('DECLARE @result'):
            sql = 'SELECT 1'  # Azure-only application lock, not emulated here.
            parameters = ()
        sql = re.sub(r' WITH \(UPDLOCK,HOLDLOCK\)', '', sql, flags=re.I)
        sql = sql.replace('DATEADD(hour,48,SYSUTCDATETIME())', "datetime('now','+48 hours')")
        sql = sql.replace('SYSUTCDATETIME()', 'CURRENT_TIMESTAMP')
        if 'TOP 1 ' in sql:
            sql = sql.replace('TOP 1 ', '') + ' LIMIT 1'
        try:
            self.cursor.execute(sql, parameters)
        except sqlite3.IntegrityError:
            raise pyodbc.IntegrityError('23000', '(2627) simulated unique conflict') from None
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
def api(monkeypatch):
    monkeypatch.setattr(pyodbc, 'connect', lambda *a, **k: pytest.fail('Real ODBC is forbidden'))
    for key in ['VOXREADY_ENTRA_IDENTITY_ENABLED', 'VOXREADY_PENDING_ACCESS_ENABLED', 'VOXREADY_MASTER_ACCESS_ENABLED']:
        monkeypatch.setenv(key, 'true')
    policy = entra.Policy('https://example.invalid/v2.0', 'api', 'https://example.invalid/keys', str(uuid.uuid4()), str(uuid.uuid4()))
    monkeypatch.setattr(entra.Policy, 'configured', lambda: policy)
    connection = sqlite3.connect(':memory:', check_same_thread=False, detect_types=sqlite3.PARSE_DECLTYPES)
    connection.executescript("""
        ATTACH DATABASE ':memory:' AS dbo;
        CREATE TABLE dbo.app_user (id TEXT PRIMARY KEY, client_id TEXT, email TEXT UNIQUE,
            display_name TEXT, role TEXT, preferred_language TEXT, is_deleted INTEGER DEFAULT 0);
        CREATE TABLE dbo.entra_identity (tenant_id TEXT,object_id TEXT,user_id TEXT UNIQUE,issuer TEXT,
            UNIQUE(tenant_id,object_id));
        CREATE TABLE dbo.legacy_access_profile (user_id TEXT);
        CREATE TABLE dbo.pending_access (id TEXT,client_id TEXT,role TEXT,expected_email TEXT,account_choice INTEGER,
            expires_at TIMESTAMP,used_at TIMESTAMP,token_hash TEXT);
        CREATE TABLE dbo.master_access (id TEXT PRIMARY KEY,display_name TEXT,created_by TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            token_hash TEXT UNIQUE,expires_at TIMESTAMP,generation INTEGER DEFAULT 0,
            used_at TIMESTAMP,completed_user_id TEXT);
    """)
    actor_id = str(uuid.uuid4())
    connection.execute("INSERT INTO dbo.app_user VALUES (?,NULL,'actor@example.invalid','Actor','master_config','es',0)", (actor_id,))
    connection.execute('INSERT INTO dbo.legacy_access_profile VALUES (?)', (actor_id,))
    connection.commit()

    @contextmanager
    def database():
        try:
            yield Cursor(connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    def actor(authorization: str = Header(None)):
        if authorization != 'Bearer actor':
            raise HTTPException(401, 'Authentication required')
        return {'oid': actor_id, 'role': 'master_config'}

    app = FastAPI()
    router = pending.create_router(verify_token_dependency=actor, database_factory=database)
    app.include_router(router)
    app.include_router(router, prefix='/v1')
    identity = entra.Identity(policy.tenant_id, str(uuid.uuid4()), policy.issuer, {'email': 'new@example.invalid'})
    client = TestClient(app, headers={'Authorization': 'Bearer actor'})
    try:
        yield client, connection, app, identity, actor_id
    finally:
        connection.close()


BASE = '/api/master/users/masters'


def create(api):
    response = api[0].post(BASE + '/pending-accesses', json={'displayName': 'Nuevo maestro', 'acknowledgeGlobalAccess': True})
    assert response.status_code == 201, response.text
    return response.json()


def issue(api, access):
    return api[0].post(f'{BASE}/pending-accesses/{access["id"]}/invitation', json={'acknowledgeGlobalAccess': True})


def activate(api, token):
    api[2].dependency_overrides[entra.require_identity] = lambda: api[3]
    return api[0].post('/api/access-invitations/complete', json={'token': token, 'acknowledgeGlobalAccess': True})


def test_preparation_creates_no_account_and_has_no_company(api):
    access = create(api)
    assert access['role'] == 'master_config' and access['clientId'] is None and access['state'] == 'pending'
    assert api[1].execute('SELECT COUNT(*) FROM dbo.app_user').fetchone()[0] == 1
    listed = api[0].get(BASE)
    assert listed.status_code == 200 and len(listed.json()['masters']) == 1
    assert listed.json()['items'] == [access]


@pytest.mark.parametrize('role', ['client_admin', 'spokesperson'])
def test_database_role_blocks_listing_creating_and_issuing_even_with_forged_claim(api, role):
    access = create(api)
    api[1].execute('UPDATE dbo.app_user SET role=?,client_id=? WHERE id=?', (role, 'company', api[4]))
    api[1].commit()
    assert api[0].get(BASE).status_code == 403
    assert api[0].post(BASE + '/pending-accesses', json={'displayName': 'Attempt', 'acknowledgeGlobalAccess': True}).status_code == 403
    assert issue(api, access).status_code == 403
    assert api[1].execute('SELECT token_hash FROM dbo.master_access').fetchone()[0] is None


def test_anonymous_requests_and_unsigned_activation_cannot_grant_master(api):
    assert api[0].get(BASE, headers={'Authorization': ''}).status_code == 401
    token = issue(api, create(api)).json()['activationPath'].split('#')[1]
    assert api[0].post('/api/access-invitations/complete', json={'token': token}, headers={'Authorization': ''}).status_code == 401
    assert api[1].execute('SELECT COUNT(*) FROM dbo.app_user').fetchone()[0] == 1


@pytest.mark.parametrize('body', [
    {'displayName': 'Master'}, {'displayName': 'Master', 'acknowledgeGlobalAccess': False},
    {'displayName': 'Master', 'acknowledgeGlobalAccess': 'true'},
    {'displayName': 'Master', 'acknowledgeGlobalAccess': True, 'role': 'master_config'},
    {'displayName': 'Master', 'acknowledgeGlobalAccess': True, 'clientId': 'company'},
    {'displayName': ' ', 'acknowledgeGlobalAccess': True},
    {'displayName': '😀' * 76, 'acknowledgeGlobalAccess': True},
])
def test_explicit_acknowledgement_and_fixed_server_role_are_required(api, body):
    assert api[0].post(BASE + '/pending-accesses', json=body).status_code == 422
    assert api[1].execute('SELECT COUNT(*) FROM dbo.master_access').fetchone()[0] == 0


def test_issuance_also_requires_acknowledgement_and_tokens_are_hashed_and_replaced(api):
    access = create(api)
    assert api[0].post(f'{BASE}/pending-accesses/{access["id"]}/invitation', json={}).status_code == 422
    first = issue(api, access)
    token = first.json()['activationPath'].split('#')[1]
    stored = api[1].execute('SELECT token_hash,generation FROM dbo.master_access').fetchone()
    assert stored == (pending.token_digest(token), 1) and len(token) == 43
    inspected = api[0].post('/api/access-invitations/inspect', json={'token': token})
    assert inspected.json()['role'] == 'master_config'
    assert inspected.headers['cache-control'] == 'no-store'
    assert not any(key in inspected.json() for key in ['email', 'displayName', 'clientId'])
    second = issue(api, access).json()['activationPath'].split('#')[1]
    assert second != token
    assert api[0].post('/api/access-invitations/inspect', json={'token': token}).status_code == 404
    assert api[0].post('/v1/api/access-invitations/inspect', json={'token': second}).status_code == 200


def test_verified_identity_creates_global_master_once_and_is_listed(api):
    access = create(api)
    token = issue(api, access).json()['activationPath'].split('#')[1]
    response = activate(api, token)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['clientId'] is None and result['role'] == 'master_config'
    assert api[1].execute('SELECT client_id,role FROM dbo.app_user WHERE id=?', (result['userId'],)).fetchone() == (None, 'master_config')
    assert api[1].execute('SELECT user_id FROM dbo.entra_identity').fetchone()[0] == result['userId']
    profile = store.resolve_user(Cursor(api[1]), entra.BoundClaims(api[3], result['userId']), allow_unassigned_master=True)
    assert profile['role'] == 'master_config' and profile['client_id'] is None
    store.require_active_company(Cursor(api[1]), profile)
    assert activate(api, token).status_code == 410 and issue(api, access).status_code == 409
    assert len(api[0].get(BASE).json()['masters']) == 2


@pytest.mark.parametrize('mapped', [False, True])
def test_existing_profile_cannot_be_promoted_or_reassigned(api, mapped):
    api[1].execute("INSERT INTO dbo.app_user VALUES ('existing','company',?,'User','spokesperson','es',0)", (api[3].claims['email'],))
    if mapped:
        api[1].execute('INSERT INTO dbo.entra_identity VALUES (?,?,?,?)', (api[3].tenant_id, api[3].object_id, 'existing', api[3].issuer))
    api[1].commit()
    token = issue(api, create(api)).json()['activationPath'].split('#')[1]
    assert activate(api, token).status_code == 409
    assert api[1].execute("SELECT role,client_id FROM dbo.app_user WHERE id='existing'").fetchone() == ('spokesperson', 'company')
    assert api[1].execute('SELECT used_at FROM dbo.master_access').fetchone()[0] is None


def test_expiry_and_failed_identity_binding_leave_no_partial_profile(api):
    token = issue(api, create(api)).json()['activationPath'].split('#')[1]
    api[1].execute("UPDATE dbo.master_access SET expires_at=datetime('now','-1 second')")
    api[1].commit()
    assert activate(api, token).status_code == 410
    assert api[1].execute('SELECT COUNT(*) FROM dbo.app_user').fetchone()[0] == 1
    api[1].execute("UPDATE dbo.master_access SET expires_at=datetime('now','+1 hour')")
    api[1].execute("CREATE TRIGGER dbo.deny_identity BEFORE INSERT ON entra_identity BEGIN SELECT RAISE(ABORT, 'conflict'); END")
    api[1].commit()
    assert activate(api, token).status_code == 409
    assert api[1].execute('SELECT COUNT(*) FROM dbo.app_user').fetchone()[0] == 1
    assert api[1].execute('SELECT used_at FROM dbo.master_access').fetchone()[0] is None


@pytest.mark.parametrize('missing', ['flag', 'schema'])
def test_unconfigured_feature_keeps_listing_existing_masters_but_blocks_creation(api, monkeypatch, missing):
    if missing == 'flag':
        monkeypatch.setenv('VOXREADY_MASTER_ACCESS_ENABLED', 'false')
    else:
        api[1].execute('DROP TABLE dbo.master_access')
        api[1].commit()
    response = api[0].get(BASE)
    assert response.status_code == 200 and response.json()['creationAvailable'] is False
    assert len(response.json()['masters']) == 1
    assert api[0].post(BASE + '/pending-accesses', json={'displayName': 'Master', 'acknowledgeGlobalAccess': True}).status_code == 503


def test_expiry_during_binding_rolls_back_identity_and_profile(api):
    token = issue(api, create(api)).json()['activationPath'].split('#')[1]
    api[1].execute("""CREATE TRIGGER dbo.expire_during_binding AFTER INSERT ON entra_identity
        BEGIN UPDATE master_access SET expires_at=datetime('now','-1 second'); END""")
    api[1].commit()
    assert activate(api, token).status_code == 410
    assert api[1].execute('SELECT COUNT(*) FROM dbo.app_user').fetchone()[0] == 1
    assert api[1].execute('SELECT COUNT(*) FROM dbo.entra_identity').fetchone()[0] == 0
    assert api[1].execute('SELECT used_at FROM dbo.master_access').fetchone()[0] is None


def test_an_older_client_without_global_acknowledgement_cannot_activate_master(api):
    token = issue(api, create(api)).json()['activationPath'].split('#')[1]
    api[2].dependency_overrides[entra.require_identity] = lambda: api[3]
    response = api[0].post('/api/access-invitations/complete', json={'token': token})
    assert response.status_code == 403
    assert api[1].execute('SELECT COUNT(*) FROM dbo.app_user').fetchone()[0] == 1
    assert api[1].execute('SELECT used_at FROM dbo.master_access').fetchone()[0] is None
