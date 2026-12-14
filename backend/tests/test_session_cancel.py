"""Cancellation persists the owned session state before the UI leaves."""

from contextlib import contextmanager
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main
import spokesperson_store


SESSION_ID = "00000000-0000-0000-0000-0000000000aa"
USER_ID = "00000000-0000-0000-0000-0000000000bb"
CLIENT_ID = "00000000-0000-0000-0000-0000000000cc"


class CancelCursor:
    def __init__(self, status, rowcount=1):
        self.status = status
        self.rowcount = rowcount
        self.updates = []

    def execute(self, sql, *params):
        self.updates.append((sql, params))
        return self


def patch_store(monkeypatch, cursor, *, role="spokesperson", owned=True):
    @contextmanager
    def fake_database(_connection_string):
        yield cursor

    monkeypatch.setattr(spokesperson_store.store, "database", fake_database)
    monkeypatch.setattr(
        spokesperson_store.store,
        "resolve_user",
        lambda *_args: {"id": USER_ID, "client_id": CLIENT_ID, "role": role},
    )

    def fake_owned_session(_cursor, _profile, _session_id):
        if not owned:
            raise HTTPException(404, "Sesión no encontrada.")
        return (SESSION_ID, SESSION_ID, cursor.status, SESSION_ID)

    monkeypatch.setattr(spokesperson_store, "owned_session", fake_owned_session)


@pytest.mark.parametrize("initial_status", ["created", "consented"])
def test_cancel_persists_created_and_consented_sessions(monkeypatch, initial_status):
    cursor = CancelCursor(initial_status)
    patch_store(monkeypatch, cursor)

    result = spokesperson_store.cancel_session("fake-sql", {"sub": USER_ID}, SESSION_ID)

    assert result == {"sessionId": SESSION_ID, "status": "cancelled"}
    assert len(cursor.updates) == 1
    sql, params = cursor.updates[0]
    assert "SET status='cancelled'" in sql
    assert "status IN ('created','consented')" in sql
    assert params == (SESSION_ID, USER_ID, CLIENT_ID)


def test_cancel_is_idempotent(monkeypatch):
    cursor = CancelCursor("cancelled")
    patch_store(monkeypatch, cursor)
    assert spokesperson_store.cancel_session("fake-sql", {"sub": USER_ID}, SESSION_ID)["status"] == "cancelled"
    assert cursor.updates == []


@pytest.mark.parametrize("status", ["analyzing", "completed", "failed"])
def test_cancel_rejects_terminal_or_processing_session(monkeypatch, status):
    cursor = CancelCursor(status)
    patch_store(monkeypatch, cursor)
    with pytest.raises(HTTPException) as error:
        spokesperson_store.cancel_session("fake-sql", {"sub": USER_ID}, SESSION_ID)
    assert error.value.status_code == 409
    assert cursor.updates == []


def test_cancel_rejects_concurrent_transition(monkeypatch):
    cursor = CancelCursor("consented", rowcount=0)
    patch_store(monkeypatch, cursor)
    with pytest.raises(HTTPException) as error:
        spokesperson_store.cancel_session("fake-sql", {"sub": USER_ID}, SESSION_ID)
    assert error.value.status_code == 409


def test_cancel_requires_ownership_and_spokesperson_role(monkeypatch):
    cursor = CancelCursor("created")
    patch_store(monkeypatch, cursor, owned=False)
    with pytest.raises(HTTPException) as error:
        spokesperson_store.cancel_session("fake-sql", {"sub": USER_ID}, SESSION_ID)
    assert error.value.status_code == 404

    patch_store(monkeypatch, cursor, role="client_admin")
    with pytest.raises(HTTPException) as error:
        spokesperson_store.cancel_session("fake-sql", {"sub": USER_ID}, SESSION_ID)
    assert error.value.status_code == 403
    assert cursor.updates == []


def test_cancel_http_route(monkeypatch):
    cursor = CancelCursor("created")
    patch_store(monkeypatch, cursor)
    monkeypatch.setattr(main, "SQL_CONN_STR", "fake-sql")
    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": USER_ID}
    try:
        response = TestClient(main.app).post(f"/v1/sessions/{SESSION_ID}/cancel")
        assert response.status_code == 200
        assert response.json() == {"sessionId": SESSION_ID, "status": "cancelled"}
    finally:
        main.app.dependency_overrides.pop(main.verify_token, None)
