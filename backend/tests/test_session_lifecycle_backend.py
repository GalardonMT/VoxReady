"""Unit and contract tests for Step 3 session lifecycle backend rules."""

import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import client_usage
import main
import master_dashboard_store


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


def _authorized_access(session_id="00112233-4455-6677-8899-aabbccddeeff"):
    return {
        "id": session_id,
        "scenario_id": "11111111-2222-3333-4444-555555555555",
        "status": "created",
        "external_session_id": session_id,
        "profile": {
            "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "client_id": "99999999-8888-7777-6666-555555555555",
            "role": "spokesperson",
        },
    }


@pytest.mark.asyncio
async def test_finish_session_rejects_missing_or_empty_blob_before_sql(monkeypatch):
    session_id = "00112233-4455-6677-8899-aabbccddeeff"
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_args, **_kwargs: _authorized_access(session_id),
    )
    monkeypatch.setattr(main, "STORAGE_CONN_STR", "test-storage")
    monkeypatch.setattr(main, "SQL_CONN_STR", "")

    storage = MagicMock()
    blob_client = storage.from_connection_string.return_value.get_container_client.return_value.get_blob_client.return_value
    blob_client.exists.return_value = False
    monkeypatch.setattr(main, "BlobServiceClient", storage)

    payload = main.FinishSessionRequest(blobPath=f"recordings/{session_id}.webm")
    with pytest.raises(HTTPException) as exc_missing:
        await main.finish_session(session_id, payload, {"sub": "user-1"})
    assert exc_missing.value.status_code == 400

    blob_client.exists.return_value = True
    blob_client.get_blob_properties.return_value = SimpleNamespace(size=0)
    with pytest.raises(HTTPException) as exc_empty:
        await main.finish_session(session_id, payload, {"sub": "user-1"})
    assert exc_empty.value.status_code == 400


@pytest.mark.asyncio
async def test_finish_session_sets_analyzing_without_finished_at_and_marks_failed_on_dispatch_failure(monkeypatch):
    session_id = "00112233-4455-6677-8899-aabbccddeeff"
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_args, **_kwargs: _authorized_access(session_id),
    )
    monkeypatch.setattr(main, "STORAGE_CONN_STR", "test-storage")
    monkeypatch.setattr(main, "SQL_CONN_STR", "Driver={ODBC Driver 18 for SQL Server};Server=test;")
    monkeypatch.setattr(main, "SERVICE_BUS_CONN_STR", "")

    storage = MagicMock()
    blob_client = storage.from_connection_string.return_value.get_container_client.return_value.get_blob_client.return_value
    blob_client.exists.return_value = True
    blob_client.get_blob_properties.return_value = SimpleNamespace(size=4096)
    monkeypatch.setattr(main, "BlobServiceClient", storage)

    executed_sqls = []

    class FakeCursor:
        def __init__(self):
            self._row = None

        def execute(self, sql, *params):
            q = _normalized(sql)
            executed_sqls.append((q, params))
            if "select id, status, rubric_version_id from session" in q:
                self._row = (session_id, "created", "rubric-v1")
            elif "select top 1 id from analysis_job" in q:
                self._row = None
            else:
                self._row = None
            return self

        def fetchone(self):
            return self._row

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return FakeCursor()

        def commit(self):
            pass

        def rollback(self):
            pass

    monkeypatch.setattr(main.pyodbc, "connect", lambda *_args, **_kwargs: FakeConn())
    monkeypatch.setattr(main, "trigger_worker_analysis", AsyncMock(return_value=False))

    payload = main.FinishSessionRequest(blobPath=f"recordings/{session_id}.webm")
    with pytest.raises(HTTPException) as exc:
        await main.finish_session(session_id, payload, {"sub": "user-1"})
    assert exc.value.status_code == 503

    analyzing_update = next(q for q, _ in executed_sqls if "set status = 'analyzing'" in q)
    assert "finished_at" not in analyzing_update
    assert "recording_blob_path = ?" in analyzing_update
    assert "recording_uploaded_at = sysutcdatetime()" in analyzing_update

    failed_job_update = next(q for q, _ in executed_sqls if "failure_code = 'worker_dispatch_failed'" in q)
    assert "is_retryable = 1" in failed_job_update

    failed_session_update = next(
        q for q, _ in executed_sqls if q.startswith("update session") and "set status = 'failed'" in q
    )
    assert "finished_at = sysutcdatetime()" in failed_session_update


def test_get_session_report_returns_410_for_cancelled_session(monkeypatch):
    session_id = "00112233-4455-6677-8899-aabbccddeeff"
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_args, **_kwargs: _authorized_access(session_id),
    )
    monkeypatch.setattr(main, "SQL_CONN_STR", "Driver={ODBC Driver 18 for SQL Server};Server=test;")

    class FakeCursor:
        def execute(self, *_args, **_kwargs):
            return self

        def fetchone(self):
            return ("cancelled", "Escenario de Crisis")

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return FakeCursor()

    monkeypatch.setattr(main.pyodbc, "connect", lambda *_args, **_kwargs: FakeConn())

    with pytest.raises(HTTPException) as exc:
        main.get_session_report(session_id, {"sub": "user-1"})
    assert exc.value.status_code == 410


def test_status_is_sole_validity_criterion_in_dashboard_usage_and_my_sessions():
    week_sql = _normalized(master_dashboard_store.WEEK_SQL)
    assert "where status='completed' and is_deleted=0" in week_sql
    assert "coalesce(finished_at, updated_at, created_at)>=?" in week_sql

    usage_src = _normalized((BACKEND_DIR / "client_usage.py").read_text(encoding="utf-8"))
    assert "in ('failed','cancelled')" not in usage_src
    assert "when s.status='cancelled' then 1 else 0 end) as abandonedsessions" in usage_src
    assert "when s.status in ('created','analyzing') then 1 else 0 end) as inprogresssessions" in usage_src

    main_src = _normalized((BACKEND_DIR / "main.py").read_text(encoding="utf-8"))
    assert "and (s.status = 'completed' or r.id is not null)" not in main_src
    assert "and s.status = 'completed'" in main_src
