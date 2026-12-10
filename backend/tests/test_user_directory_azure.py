"""Opt-in Azure SQL integration: synthetic accounts, always rolled back.

Only token signature validation is substituted. Production routes, identity
mapping, authorization, SQL pagination and status updates execute unchanged.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import sys
import uuid

import pyodbc
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main
import entra_access
from scripts.prepare_user_directory import verify


pytestmark = pytest.mark.skipif(
    os.getenv('VOXREADY_TEST_AZURE_SQL') != '1', reason='Azure SQL integration is opt-in',
)


@pytest.fixture
def azure(monkeypatch):
    value = os.environ['SQL_CONNECTION_STRING']
    parts = dict((k.strip().lower(), v.strip()) for k, v in
                 (p.split('=', 1) for p in value.split(';') if '=' in p))
    assert '.database.windows.net' in parts.get('server', '').lower(), 'Azure SQL is required'
    expected_database = os.environ['VOXREADY_TEST_EXPECTED_DATABASE']
    if 'DRIVER=' not in value.upper():
        value = 'DRIVER={ODBC Driver 18 for SQL Server};' + value
    connection = pyodbc.connect(value, timeout=20, autocommit=False)
    connection.timeout = 20
    marker = 'panel-qa-' + uuid.uuid4().hex
    tenant = str(uuid.uuid4())
    known_ids = set()
    try:
        cursor = connection.cursor()
        assert cursor.execute('SELECT DB_NAME()').fetchone()[0] == expected_database
        verify(cursor)
        cursor.execute('SET XACT_ABORT OFF; SET LOCK_TIMEOUT 10000; IF @@TRANCOUNT=0 BEGIN TRANSACTION;')
        companies = [str(uuid.uuid4()), str(uuid.uuid4())]
        for index, company in enumerate(companies):
            cursor.execute("INSERT INTO dbo.client(id,name,status) VALUES(?,?,'active')", company, marker + str(index))

        def add(name, role='spokesperson', company=None, binding='entra', status='active', day=1):
            user_id = str(uuid.uuid4())
            known_ids.add(user_id)
            company = company or (None if role == 'master_config' else companies[0])
            cursor.execute("""INSERT INTO dbo.app_user
                (id,client_id,email,display_name,role,account_status,created_at)
                VALUES(?,?,?,?,?,?,?)""", user_id, company, user_id + '@example.invalid',
                marker + '-' + name, role, status, f'2026-01-{day:02}T00:00:00')
            if binding == 'entra':
                cursor.execute('INSERT INTO dbo.entra_identity(tenant_id,object_id,user_id,issuer) VALUES(?,?,?,?)',
                               tenant, user_id, user_id, 'https://example.invalid/qa')
            elif binding == 'legacy':
                cursor.execute('INSERT INTO dbo.legacy_access_profile(user_id) VALUES(?)', user_id)
            return user_id

        users = {
            'master': add('master', 'master_config'),
            'admin': add('admin', 'client_admin'),
            'speaker': add('speaker'),
            'foreign': add('foreign', company=companies[1]),
            'unverified': add('unverified', binding=None),
        }

        @contextmanager
        def database(_connection_string):
            request_cursor = connection.cursor()
            try:
                yield request_cursor
            finally:
                request_cursor.close()

        def verified_identity(authorization):
            user_id = (authorization or '').removeprefix('Bearer ')
            if user_id not in known_ids:
                raise HTTPException(401, 'Test identity required')
            return entra_access.Identity(tenant, user_id, 'https://example.invalid/qa', {'oid': user_id})

        monkeypatch.setenv('VOXREADY_ENTRA_IDENTITY_ENABLED', 'true')
        monkeypatch.setattr(main.master_store, 'database', database)
        monkeypatch.setattr(main, '_verify_identity_token', lambda authorization: verified_identity(authorization).claims)
        monkeypatch.setattr(entra_access, 'verify', verified_identity)
        with TestClient(main.app) as api:
            yield api, users, companies, marker, add, cursor
    finally:
        connection.rollback()
        try:
            # Confirm cleanup in the real database without listing existing users.
            assert connection.cursor().execute('SELECT COUNT(*) FROM dbo.app_user WHERE display_name LIKE ?', marker + '%').fetchone()[0] == 0
        finally:
            connection.close()


def auth(user_id):
    return {'Authorization': 'Bearer ' + user_id}


def test_azure_activated_accounts_and_real_creation_order(azure):
    api, users, _, marker, add, _ = azure
    legacy = add('legacy', binding='legacy')
    suspended = add('suspended', status='suspended')
    expected = {users[key] for key in ('master', 'admin', 'speaker', 'foreign')} | {legacy, suspended}
    response = api.get('/v1/api/master/users', params={'query': marker}, headers=auth(users['master']))
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert {item['id'].lower() for item in response.json()['items']} == expected
    for number in range(23):
        add(f'page-{number:02}', day=number + 1)
    first = api.get('/v1/api/master/users', params={'query': marker + '-page-', 'role': 'spokesperson'}, headers=auth(users['master'])).json()
    second = api.get('/v1/api/master/users', params={'query': marker + '-page-', 'page': 2}, headers=auth(users['master'])).json()
    assert (first['total'], first['pageSize'], first['totalPages']) == (23, 10, 3)
    assert len(first['items']) == len(second['items']) == 10
    assert not {p['id'] for p in first['items']} & {p['id'] for p in second['items']}
    for order, suffix in [('name_asc', '00'), ('name_desc', '22'), ('created_asc', '00'), ('created_desc', '22')]:
        result = api.get('/v1/api/master/users', params={'query': marker + '-page-', 'order': order}, headers=auth(users['master'])).json()
        assert result['items'][0]['displayName'].endswith('page-' + suffix)


def test_azure_search_role_and_literal_wildcards(azure):
    api, users, _, marker, add, _ = azure
    for value in ('%', '_', '[', '~'):
        special = add('literal' + value)
        result = api.get('/api/master/users', params={'query': marker + '-literal' + value}, headers=auth(users['master'])).json()
        assert [item['id'].lower() for item in result['items']] == [special]
    result = api.get('/api/master/users', params={'query': users['speaker'] + '@example.invalid'}, headers=auth(users['master'])).json()
    assert [item['id'].lower() for item in result['items']] == [users['speaker']]
    result = api.get('/api/master/users', params={'query': marker, 'role': 'client_admin'}, headers=auth(users['master'])).json()
    assert [item['id'].lower() for item in result['items']] == [users['admin']]


def test_azure_admin_scope_read_only_and_suspended_accounts_visible(azure):
    api, users, companies, _, _, _ = azure
    response = api.patch(f"/api/master/users/{users['speaker']}/status", json={'status': 'suspended'}, headers=auth(users['master']))
    assert response.status_code == 200
    response = api.get('/api/client/users', params={'clientId': companies[1], 'role': 'master_config'}, headers=auth(users['admin']))
    assert response.status_code == 200
    assert [item['id'].lower() for item in response.json()['items']] == [users['speaker']]
    assert response.json()['items'][0]['status'] == 'suspended'
    assert api.get('/api/master/users', headers=auth(users['admin'])).status_code == 403
    assert api.patch(f"/api/master/users/{users['speaker']}/status", json={'status': 'active'}, headers=auth(users['admin'])).status_code == 403
    # The existing report route continues to work for suspended spokespersons.
    report = api.get(f"/api/client/spokespersons/{users['speaker']}/detail", headers=auth(users['admin']))
    assert report.status_code == 200


def test_azure_suspension_rechecks_existing_session_and_preserves_company_state(azure):
    api, users, companies, _, _, cursor = azure
    session = auth(users['admin'])
    assert api.get('/api/client/users', headers=session).status_code == 200
    endpoint = f"/api/master/users/{users['admin']}/status"
    assert api.patch(endpoint, json={'status': 'suspended'}, headers=auth(users['master'])).status_code == 200
    blocked = api.get('/api/client/users', headers=session)
    assert blocked.status_code == 403 and blocked.headers['X-VoxReady-Access-Blocked'] == 'account'
    assert api.patch(endpoint, json={'status': 'active'}, headers=auth(users['master'])).status_code == 200
    assert api.get('/api/client/users', headers=session).status_code == 200
    cursor.execute("UPDATE dbo.client SET status='suspended' WHERE id=?", companies[0])
    blocked = api.get('/api/client/users', headers=session)
    assert blocked.status_code == 403 and blocked.headers['X-VoxReady-Access-Blocked'] == 'company'


def test_azure_masters_protected_and_validation(azure):
    api, users, _, _, _, _ = azure
    assert api.patch(f"/api/master/users/{users['master']}/status", json={'status': 'suspended'}, headers=auth(users['master'])).status_code == 403
    assert api.patch(f"/api/master/users/{users['unverified']}/status", json={'status': 'suspended'}, headers=auth(users['master'])).status_code == 404
    assert api.get('/api/master/users').status_code == 401
    for query in ({'page': 0}, {'role': 'invalid'}, {'order': 'invalid'}):
        assert api.get('/api/master/users', params=query, headers=auth(users['master'])).status_code == 422
