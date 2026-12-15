"""PDF download, pagination and access controls for report history."""
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import sys
from unittest.mock import MagicMock

import pytest
import reportlab.rl_config
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main
import progress_store
from report_pdf import build_report_pdf

SESSION = '11111111-1111-1111-1111-111111111111'
CLIENT = '22222222-2222-2222-2222-222222222222'
PERSON = '33333333-3333-3333-3333-333333333333'


@pytest.fixture
def api():
    main.app.dependency_overrides[main.verify_token] = lambda: {'sub': PERSON}
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def test_pdf_contains_report_sections_and_splits_long_transcript(monkeypatch):
    monkeypatch.setattr(reportlab.rl_config, 'pageCompression', 0)
    report = {
        'sessionId': SESSION, 'scenarioTitle': 'Crisis de prueba', 'overallScore': 0,
        'narrative': {'strengths': ['Explicacion clara'], 'improvements': ['Ritmo'], 'crossSignal': 'Coherente'},
        'visumExecutive': {'sintesisEjecutiva': {'diagnosticoGeneral': 'Diagnostico de prueba'}},
        'areaScores': [{'area': 'voz', 'value': 0, 'weight': 20}],
        'metrics': {'audio': {'wpm': 123}},
        'dialogueTurns': [{'questionText': 'Pregunta de prueba', 'transcript': 'Respuesta de prueba'}],
        'transcript': ('palabra ' * 5000) + ' FINTRANSCRIPCION',
        'recordingUrl': 'https://secret.example/video?sig=secret',
    }
    pdf = build_report_pdf(report)
    assert pdf.startswith(b'%PDF-')
    for expected in (b'Crisis de prueba', b'Explicacion clara', b'Diagnostico de prueba', b'Pregunta de prueba', b'FINTRANSCRIPCION', b'0 / 100', b'Peso'):
        assert expected in pdf
    assert b'sig=secret' not in pdf
    assert pdf.count(b'/Type /Page\n') > 1


def test_session_report_attaches_rubric_config_and_area_weights(monkeypatch, api):
    monkeypatch.setattr(
        main.spokesperson_store,
        'require_session_access',
        lambda *_a, **_kw: {'id': SESSION, 'external_session_id': SESSION, 'profile': {'role': 'spokesperson'}},
    )
    monkeypatch.setattr(main, 'SQL_CONN_STR', '')
    monkeypatch.setattr(main, 'STORAGE_CONN_STR', 'storage')
    storage = MagicMock()
    blob = storage.from_connection_string.return_value.get_container_client.return_value.get_blob_client.return_value
    blob.exists.return_value = True
    blob.download_blob.return_value.readall.return_value = (
        b'{"overallScore": 42, "areaScores": [{"area": "expression", "value": 67}, {"area": "voice", "value": 90}]}'
    )
    monkeypatch.setattr(main, 'BlobServiceClient', storage)
    monkeypatch.setattr(
        main,
        '_evaluate_session_recording_retention',
        lambda _: {'allowed': False, 'reason': 'metrics_only', 'expiresAt': None, 'effectivePolicy': {}},
    )
    monkeypatch.setattr(
        main,
        '_load_session_rubric_snapshot',
        lambda _sid: {
            'rubricVersionId': '44444444-4444-4444-4444-444444444444',
            'versionLabel': 'v2.1',
            'areaWeights': {'expression': 30.0, 'voice': 20.0, 'coherence': 35.0, 'empathy': 15.0},
            'thresholds': {'voice.wpm': {'optimalLow': 120, 'optimalHigh': 150}},
        },
    )
    response = api.get(f'/v1/api/sessions/{SESSION}/report')
    assert response.status_code == 200
    body = response.json()
    assert body['rubricConfig']['versionLabel'] == 'v2.1'
    assert body['rubricConfig']['areaWeights']['expression'] == 30.0
    assert body['areaScores'] == [
        {'area': 'expression', 'value': 67, 'weight': 30.0},
        {'area': 'voice', 'value': 90, 'weight': 20.0},
    ]


@pytest.mark.parametrize('role', ['spokesperson', 'client_admin', 'master_config'])
def test_download_uses_report_access_and_returns_pdf(monkeypatch, api, role):
    calls = []
    def access(_connection, user, session_id, *, read_only):
        calls.append((user, session_id, read_only))
        return {'id': SESSION, 'external_session_id': SESSION, 'profile': {'role': role}}
    monkeypatch.setattr(main.spokesperson_store, 'require_session_access', access)
    monkeypatch.setattr(main, 'SQL_CONN_STR', '')
    monkeypatch.setattr(main, 'STORAGE_CONN_STR', 'storage')
    storage = MagicMock()
    blob = storage.from_connection_string.return_value.get_container_client.return_value.get_blob_client.return_value
    blob.exists.return_value = True
    blob.download_blob.return_value.readall.return_value = b'{"overallScore": 0, "narrative": {"strengths": ["Claro"]}}'
    monkeypatch.setattr(main, 'BlobServiceClient', storage)
    monkeypatch.setattr(main, '_evaluate_session_recording_retention', lambda _: {'allowed': False, 'reason': 'metrics_only', 'expiresAt': None, 'effectivePolicy': {}})
    response = api.get(f'/v1/api/sessions/{SESSION}/report/pdf')
    assert response.status_code == 200
    assert response.content.startswith(b'%PDF-')
    assert response.headers['content-type'] == 'application/pdf'
    assert response.headers['cache-control'] == 'no-store'
    assert 'attachment;' in response.headers['content-disposition']
    assert calls == [({'sub': PERSON}, SESSION, True)]


@pytest.mark.parametrize('status', [403, 404, 409, 422])
def test_download_propagates_access_or_report_errors(monkeypatch, api, status):
    def fail(*_args, **_kwargs):
        raise HTTPException(status, 'No disponible')
    monkeypatch.setattr(main.spokesperson_store, 'require_session_access', fail)
    response = api.get(f'/v1/api/sessions/{SESSION}/report/pdf')
    assert response.status_code == status
    assert not response.content.startswith(b'%PDF-')


@pytest.mark.parametrize('session_status,expected', [('processing', 409), ('failed', 422)])
def test_download_waits_for_analysis_or_reports_failure(monkeypatch, api, session_status, expected):
    monkeypatch.setattr(main.spokesperson_store, 'require_session_access', lambda *_a, **_kw: {'id': SESSION})
    monkeypatch.setattr(main, 'SQL_CONN_STR', 'fake')
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *_args): return False
        def cursor(self): return self
        def execute(self, sql, *_args):
            self.sql = sql
            return self
        def fetchone(self):
            return ('error de análisis',) if 'failure_reason' in self.sql else (session_status, 'Escenario')
    monkeypatch.setattr(main.pyodbc, 'connect', lambda *_a, **_kw: Connection())
    response = api.get(f'/v1/api/sessions/{SESSION}/report/pdf')
    assert response.status_code == expected
    assert not response.content.startswith(b'%PDF-')


@pytest.mark.parametrize('role,client_id,expected', [
    ('master_config', None, 200), ('client_admin', CLIENT, 200),
    ('client_admin', PERSON, 403), ('spokesperson', CLIENT, 403),
])
def test_report_history_authorizes_tenant_and_role(monkeypatch, api, role, client_id, expected):
    @contextmanager
    def database(_connection):
        yield object()
    monkeypatch.setattr(main.master_store, 'database', database)
    monkeypatch.setattr(main.master_store, 'resolve_user', lambda *_a, **_kw: {'role': role, 'client_id': client_id})
    membership = MagicMock(return_value=(PERSON, CLIENT))
    monkeypatch.setattr(main.client_store, 'require_client_spokesperson', membership)
    monkeypatch.setattr(progress_store, 'report_history', lambda *_args: {'items': [], 'page': 1, 'total': 0, 'totalPages': 1})
    response = api.get(f'/v1/api/clients/{CLIENT}/spokespersons/{PERSON}/reports')
    assert response.status_code == expected
    assert membership.called == (expected == 200)


def test_report_history_queries_stable_paginated_completed_reports():
    class Cursor:
        def __init__(self): self.calls = []
        def execute(self, sql, *params): self.calls.append((sql, params)); return self
        def fetchone(self): return (12,)
        def fetchall(self): return [(SESSION, 'public-session', 'Escenario', None, datetime(2026, 1, 1), 'report', 0, datetime(2026, 1, 2))]
    cursor = Cursor()
    result = progress_store.report_history(cursor, PERSON, CLIENT, 2)
    assert result['totalPages'] == 2
    assert result['items'][0]['sessionId'] == 'public-session'
    assert result['items'][0]['overallScore'] == 0
    assert cursor.calls[1][1] == (PERSON, CLIENT, 10, 10)
    assert "s.status = 'completed'" in cursor.calls[1][0]
    assert 'OFFSET ? ROWS FETCH NEXT ? ROWS ONLY' in cursor.calls[1][0]
