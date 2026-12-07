from datetime import datetime

import main


class HistoryCursor:
    def __init__(self, rows):
        self.rows = rows
        self.query = ""
        self.params = []

    def execute(self, query, params):
        self.query = query
        self.params = params

    def fetchall(self):
        return self.rows


class HistoryConnection:
    def __init__(self, cursor):
        self.history_cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def cursor(self):
        return self.history_cursor


def test_spokesperson_history_uses_real_completion_time_and_actor_scope(monkeypatch):
    cursor = HistoryCursor([(
        'session-1', 'scenario-1', 'Escenario real',
        datetime(2026, 12, 1, 10), 'completed', 82, 1,
        datetime(2026, 12, 1, 12), 'Contexto real del escenario',
    )])
    monkeypatch.setattr(main, 'SQL_CONN_STR', 'test-connection')
    monkeypatch.setattr(main.pyodbc, 'connect', lambda *_args, **_kwargs: HistoryConnection(cursor))
    monkeypatch.setattr(main.master_store, 'resolve_user', lambda *_args, **_kwargs: {
        'id': 'user-1', 'client_id': 'client-1', 'role': 'spokesperson',
    })
    monkeypatch.setattr(main.master_store, 'require_active_company', lambda *_args: None)

    result = main.list_my_sessions(status='completed', user={})

    assert len(result) == 1
    assert result[0]['scenarioId'] == 'scenario-1'
    assert result[0]['scenarioDescription'] == 'Contexto real del escenario'
    assert result[0]['practicedAt'] == '2026-12-01T12:00:00Z'
    assert 'LEFT JOIN topic t ON t.id = sc.topic_id' in cursor.query
    assert 'ORDER BY practiced_at DESC' in cursor.query
    assert 's.user_id = ? AND s.client_id = ?' in cursor.query
    assert cursor.params == ['user-1', 'client-1']


def test_spokesperson_history_is_empty_without_sessions(monkeypatch):
    cursor = HistoryCursor([])
    monkeypatch.setattr(main, 'SQL_CONN_STR', 'test-connection')
    monkeypatch.setattr(main.pyodbc, 'connect', lambda *_args, **_kwargs: HistoryConnection(cursor))
    monkeypatch.setattr(main.master_store, 'resolve_user', lambda *_args, **_kwargs: {
        'id': 'user-1', 'client_id': 'client-1', 'role': 'spokesperson',
    })
    monkeypatch.setattr(main.master_store, 'require_active_company', lambda *_args: None)

    assert main.list_my_sessions(status='completed', user={}) == []
