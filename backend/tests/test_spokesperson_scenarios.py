"""Detalle del vocero con consultas reales sobre datos sintéticos en memoria.

SQLite verifica filtros, orden y conteos. No valida bloqueos ni ejecución en
Azure SQL; el adaptador solo traduce TOP 1 y el hint del inicio de sesión.
"""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import sys
import uuid

import pyodbc
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import spokesperson_store as subject
from schemas.scenario import ScenarioDetailResponse


USER_ID, CLIENT_ID, SCENARIO_ID, TOPIC_ID, OTHER_CLIENT_ID, OTHER_SCENARIO_ID = (
    str(uuid.UUID(int=value)) for value in range(1, 7)
)
CLAIMS = {'sub': USER_ID, 'client_id': OTHER_CLIENT_ID, 'role': 'master_config'}
SUMMARY_FIELDS = {
    'id', 'title', 'context', 'category', 'audience', 'difficulty',
    'estimatedMinutes', 'questionCount', 'languages',
}
DETAIL_FIELDS = SUMMARY_FIELDS | {'optics', 'keyMessages', 'redLines'}


class LocalCursor:
    def __init__(self, connection):
        self.cursor = connection.cursor()
        self.executions = []

    def execute(self, sql, *params):
        self.executions.append(sql)
        if len(params) == 1 and isinstance(params[0], tuple):
            params = params[0]
        sql = sql.replace(' WITH (UPDLOCK,HOLDLOCK)', '')
        if 'SELECT TOP 1 ' in sql:
            sql = sql.replace('SELECT TOP 1 ', 'SELECT ', 1) + ' LIMIT 1'
        self.cursor.execute(sql, params)
        return self

    @property
    def description(self):
        return self.cursor.description

    def fetchone(self):
        return self.cursor.fetchone()

    def fetchall(self):
        return self.cursor.fetchall()


@pytest.fixture
def db(monkeypatch):
    def refuse_external_connection(*_args, **_kwargs):
        raise AssertionError('Estas pruebas no deben conectarse a Azure SQL.')

    monkeypatch.setattr(pyodbc, 'connect', refuse_external_connection)
    monkeypatch.setattr(subject.store.entra_access, 'legacy_filter', lambda: '')
    connection = sqlite3.connect(':memory:', check_same_thread=False)
    connection.create_function('NEWID', 0, lambda: str(uuid.uuid4()))
    connection.executescript("""
        ATTACH DATABASE ':memory:' AS dbo;
        CREATE TABLE dbo.app_user(id TEXT, client_id TEXT, role TEXT, is_deleted INT);
        CREATE TABLE dbo.client(id TEXT, status TEXT, is_deleted INT);
        CREATE TABLE dbo.topic(id TEXT, context TEXT, audience TEXT, optics TEXT,
                               status TEXT, is_deleted INT);
        CREATE TABLE dbo.scenario(id TEXT, topic_id TEXT, client_id TEXT, title TEXT,
                                  category TEXT, difficulty TEXT, estimated_minutes INT,
                                  question_count INT, status TEXT, is_deleted INT, created_at INT);
        CREATE TABLE dbo.question(id TEXT, text TEXT, status TEXT, is_deleted INT);
        CREATE TABLE dbo.scenario_question(scenario_id TEXT, question_id TEXT,
                                          sequence_no INT, status TEXT);
        CREATE TABLE dbo.topic_key_message(id TEXT, topic_id TEXT, text TEXT,
                                          sort_order INT, status TEXT);
        CREATE TABLE dbo.topic_red_line(id TEXT, topic_id TEXT, text TEXT,
                                       sort_order INT, status TEXT);
        CREATE TABLE dbo.rubric_version(id TEXT, status TEXT, published_at INT, created_at INT);
        CREATE TABLE dbo.session(id TEXT, user_id TEXT, client_id TEXT, scenario_id TEXT,
                                 language TEXT, status TEXT, rubric_version_id TEXT,
                                 external_session_id TEXT, idempotency_key TEXT);
        CREATE TABLE dbo.session_question(id TEXT, session_id TEXT, question_id TEXT,
                                          sequence_no INT, question_text TEXT);
    """)
    connection.execute('INSERT INTO dbo.app_user VALUES(?,?,?,0)', (USER_ID, CLIENT_ID, 'spokesperson'))
    connection.executemany('INSERT INTO dbo.client VALUES(?,?,0)', [(CLIENT_ID, 'active'), (OTHER_CLIENT_ID, 'active')])
    connection.executemany('INSERT INTO dbo.topic VALUES(?,?,?,?,?,0)', [
        (TOPIC_ID, 'Contexto completo.\nSegunda línea.', 'leadership', 'empathetic', 'active'),
        ('other-topic', 'Contexto ajeno', 'technical', 'technical', 'active'),
    ])
    connection.executemany('INSERT INTO dbo.scenario VALUES(?,?,?,?,?,?,?,?,?,0,1)', [
        (SCENARIO_ID, TOPIC_ID, CLIENT_ID, 'Interrupción del servicio', 'operational', 'intermediate', 8, 99, 'active'),
        (OTHER_SCENARIO_ID, 'other-topic', OTHER_CLIENT_ID, 'Escenario ajeno', 'health', 'basic', 5, 1, 'active'),
    ])
    connection.executemany('INSERT INTO dbo.question VALUES(?,?,?,0)', [
        ('q1', 'Pregunta vigente', 'active'),
        ('q2', 'Pregunta retirada del banco y conservada en el escenario', 'archived'),
        ('q3', 'Asignación retirada', 'active'),
        ('q4', 'Pregunta del banco sin asignación', 'active'),
    ])
    connection.executemany('INSERT INTO dbo.scenario_question VALUES(?,?,?,?)', [
        (SCENARIO_ID, 'q1', 1, 'active'),
        (SCENARIO_ID, 'q2', 2, 'active'),
        (SCENARIO_ID, 'q3', 3, 'archived'),
        (OTHER_SCENARIO_ID, 'q4', 1, 'active'),
    ])
    # Se insertan fuera de orden; hay empates y contenido archivado y ajeno.
    connection.executemany('INSERT INTO dbo.topic_key_message VALUES(?,?,?,?,?)', [
        ('m3', TOPIC_ID, 'Tercer mensaje', 2, 'active'),
        ('m2', TOPIC_ID, 'Segundo mensaje', 1, 'active'),
        ('m1', TOPIC_ID, 'Primer mensaje', 1, 'active'),
        ('m0', TOPIC_ID, 'Mensaje archivado', 0, 'archived'),
        ('m4', 'other-topic', 'Mensaje ajeno', 1, 'active'),
    ])
    connection.executemany('INSERT INTO dbo.topic_red_line VALUES(?,?,?,?,?)', [
        ('r2', TOPIC_ID, 'Segunda línea roja', 2, 'active'),
        ('r1', TOPIC_ID, 'Primera línea roja', 1, 'active'),
        ('r0', TOPIC_ID, 'Línea roja archivada', 0, 'archived'),
        ('r3', 'other-topic', 'Línea roja ajena', 1, 'active'),
    ])
    connection.execute("INSERT INTO dbo.rubric_version VALUES('rubric', 'published', 1, 1)")
    cursor = LocalCursor(connection)

    @contextmanager
    def database(_connection_string):
        yield cursor

    monkeypatch.setattr(subject.store, 'database', database)
    try:
        yield connection, cursor
    finally:
        connection.close()


def test_detail_returns_only_preparation_data_in_configured_order_and_is_read_only(db):
    connection, cursor = db
    connection.execute('PRAGMA query_only=ON')

    detail = subject.scenario_detail('local-test', CLAIMS, SCENARIO_ID)

    assert set(detail) == DETAIL_FIELDS
    assert detail['context'] == 'Contexto completo.\nSegunda línea.'
    assert detail['audience'] == 'leadership'
    assert detail['optics'] == 'empathetic'
    assert detail['languages'] == ['es']
    assert detail['keyMessages'] == ['Primer mensaje', 'Segundo mensaje', 'Tercer mensaje']
    assert detail['redLines'] == ['Primera línea roja', 'Segunda línea roja']
    assert detail['questionCount'] == 2
    assert ScenarioDetailResponse.model_validate(detail).model_dump() == detail
    assert all(sql.lstrip().startswith('SELECT') for sql in cursor.executions)
    assert connection.execute('SELECT COUNT(*) FROM dbo.session').fetchone()[0] == 0


def test_detail_returns_empty_lists_when_only_archived_content_remains(db):
    connection, _cursor = db
    connection.execute("UPDATE dbo.topic_key_message SET status='archived' WHERE topic_id=?", (TOPIC_ID,))
    connection.execute("UPDATE dbo.topic_red_line SET status='archived' WHERE topic_id=?", (TOPIC_ID,))
    connection.execute('PRAGMA query_only=ON')

    detail = subject.scenario_detail('local-test', CLAIMS, SCENARIO_ID)

    assert detail['keyMessages'] == []
    assert detail['redLines'] == []


@pytest.mark.parametrize('table,change', [
    ('scenario', "status='archived'"), ('scenario', 'is_deleted=1'),
    ('topic', "status='archived'"), ('topic', 'is_deleted=1'),
    ('client', "status='suspended'"), ('client', 'is_deleted=1'),
])
def test_unavailable_scenario_topic_or_company_is_hidden(db, table, change):
    connection, _cursor = db
    # Tabla y cambio provienen exclusivamente de los casos estáticos anteriores.
    connection.execute(f'UPDATE dbo.{table} SET {change}')
    connection.execute('PRAGMA query_only=ON')

    with pytest.raises(HTTPException) as error:
        subject.scenario_detail('local-test', CLAIMS, SCENARIO_ID)

    assert error.value.status_code == 404
    assert subject.list_catalog('local-test', CLAIMS)['items'] == []


@pytest.mark.parametrize('scenario_id', [OTHER_SCENARIO_ID, str(uuid.UUID(int=99))])
def test_foreign_and_missing_scenarios_have_the_same_opaque_error(db, scenario_id):
    connection, cursor = db
    connection.execute('PRAGMA query_only=ON')

    with pytest.raises(HTTPException) as error:
        subject.scenario_detail('local-test', CLAIMS, scenario_id)

    assert error.value.status_code == 404
    assert error.value.detail == 'Escenario no disponible para tu empresa.'
    # No se buscan mensajes para un escenario que no pasó la autorización.
    assert len(cursor.executions) == 2


def test_unassigned_user_is_rejected_using_the_database_profile(db):
    connection, _cursor = db
    connection.execute('UPDATE dbo.app_user SET client_id=NULL')

    with pytest.raises(HTTPException) as error:
        subject.scenario_detail('local-test', CLAIMS, SCENARIO_ID)

    assert error.value.status_code == 403


def test_catalog_detail_and_new_session_agree_on_assigned_questions(db):
    connection, cursor = db
    catalog = subject.list_catalog('local-test', CLAIMS)
    detail = subject.scenario_detail('local-test', CLAIMS, SCENARIO_ID)
    created, session_id = subject.create_session_in_transaction(
        cursor, {'id': USER_ID, 'client_id': CLIENT_ID}, SCENARIO_ID, 'es',
    )

    assert len(catalog['items']) == 1
    assert set(catalog['items'][0]) == SUMMARY_FIELDS
    assert catalog['items'][0]['questionCount'] == detail['questionCount'] == created['questionCount'] == 2
    assert connection.execute(
        'SELECT question_id FROM dbo.session_question WHERE session_id=? ORDER BY sequence_no', (session_id,),
    ).fetchall() == [('q1',), ('q2',)]
    assert connection.execute('SELECT question_count FROM dbo.scenario WHERE id=?', (SCENARIO_ID,)).fetchone()[0] == 99


def test_zero_assigned_questions_are_reported_and_start_is_still_rejected(db):
    connection, cursor = db
    connection.execute("UPDATE dbo.scenario_question SET status='archived' WHERE scenario_id=?", (SCENARIO_ID,))
    assert subject.scenario_detail('local-test', CLAIMS, SCENARIO_ID)['questionCount'] == 0
    with pytest.raises(HTTPException) as error:
        subject.create_session_in_transaction(cursor, {'id': USER_ID, 'client_id': CLIENT_ID}, SCENARIO_ID, 'es')
    assert error.value.status_code == 409
    assert connection.execute('SELECT COUNT(*) FROM dbo.session').fetchone()[0] == 0


@pytest.fixture
def http_client(db, monkeypatch):
    monkeypatch.setenv('DEV_AUTH', 'false')
    import main

    monkeypatch.setitem(main.app.dependency_overrides, main.verify_token, lambda: CLAIMS)
    db[0].execute('PRAGMA query_only=ON')
    with TestClient(main.app) as client:
        yield client


@pytest.mark.parametrize('prefix', ['', '/v1'])
def test_http_detail_and_catalog_keep_aliases_contract_and_private_cache(http_client, prefix):
    detail = http_client.get(f'{prefix}/scenarios/{SCENARIO_ID}')
    catalog = http_client.get(f'{prefix}/scenarios', params={'category': 'operational', 'q': 'Segunda línea', 'pageSize': 9})

    assert detail.status_code == catalog.status_code == 200
    assert set(detail.json()) == DETAIL_FIELDS
    assert set(catalog.json()['items'][0]) == SUMMARY_FIELDS
    assert catalog.json()['total'] == 1
    assert catalog.json()['pageSize'] == 9
    assert detail.headers['cache-control'] == catalog.headers['cache-control'] == 'private, no-store'


@pytest.mark.parametrize('prefix', ['', '/v1'])
def test_http_response_filters_questions_and_internal_metadata(http_client, db, monkeypatch, prefix):
    detail = subject.scenario_detail('local-test', CLAIMS, SCENARIO_ID)
    detail.update(questions=[{'id': 'q1', 'text': 'No anticipar'}], questionIds=['q1'], topicId=TOPIC_ID, clientId=CLIENT_ID)
    monkeypatch.setattr(subject, 'scenario_detail', lambda *_args: detail)

    response = http_client.get(f'{prefix}/scenarios/{SCENARIO_ID}')

    assert response.status_code == 200
    assert set(response.json()) == DETAIL_FIELDS


@pytest.mark.parametrize('prefix', ['', '/v1'])
@pytest.mark.parametrize('scenario_id', [OTHER_SCENARIO_ID, str(uuid.UUID(int=99))])
def test_http_foreign_and_missing_detail_return_404(http_client, prefix, scenario_id):
    response = http_client.get(f'{prefix}/scenarios/{scenario_id}')
    assert response.status_code == 404
    assert response.json() == {'detail': 'Escenario no disponible para tu empresa.'}
