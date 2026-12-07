"""Unit and HTTP contract tests for Master failed sessions rescue and re-evaluation (Step 5)."""

from contextlib import contextmanager
from datetime import datetime, timezone
import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main
import session_rescue_store as rescue
from session_reconciler import BlobCheckResult, BlobInspectionError


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


class ListCursor:
    def __init__(self, counts_row, item_rows):
        self.counts_row = counts_row
        self.item_rows = item_rows
        self.calls = []
        self._row = None
        self._rows = []

    def execute(self, sql, *params):
        q = _normalized(sql)
        self.calls.append((q, params))
        if "count_big(*) as total" in q:
            self._row = self.counts_row
        else:
            self._rows = list(self.item_rows)
        return self

    def fetchone(self):
        return self._row

    def fetchall(self):
        return list(self._rows)


class PrepareCursor:
    def __init__(self, *, session_row, last_job_row, turns_rows=None):
        self.session_row = session_row
        self.last_job_row = last_job_row
        self.turns_rows = list(turns_rows or [])
        self.calls = []
        self._row = None
        self._rows = []

    def execute(self, sql, *params):
        q = _normalized(sql)
        self.calls.append((q, params))
        if "from dbo.session with (updlock, holdlock)" in q:
            self._row = self.session_row
        elif "from dbo.analysis_job" in q and "select top 1 attempt_no" in q:
            self._row = self.last_job_row
        elif "object_id(n'dbo.session_turn'" in q:
            self._row = (123,) if self.turns_rows else (None,)
        elif "from dbo.session_turn" in q:
            self._rows = list(self.turns_rows)
        else:
            self._row = None
            self._rows = []
        return self

    def fetchone(self):
        return self._row

    def fetchall(self):
        return list(self._rows)


def test_list_failed_sessions_triggers_on_demand_reconciliation_and_returns_counts(monkeypatch):
    reconcile_calls = []

    def fake_reconcile(_cursor, **kwargs):
        reconcile_calls.append(kwargs)
        return {
            "skipped": False,
            "scanned": 4,
            "repairedToCompleted": 1,
            "markedFailed": 1,
            "markedCancelled": 2,
            "errored": 0,
        }

    monkeypatch.setattr(rescue, "reconcile_stale_sessions", fake_reconcile)
    ts = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
    cursor = ListCursor(
        counts_row=(2, 1),
        item_rows=[
            (
                "00000000-0000-0000-0000-000000000010",
                "sess-ext-10",
                "00000000-0000-0000-0000-000000000100",
                "Acme Corp",
                "00000000-0000-0000-0000-000000000200",
                "Ana Torres",
                "ana@acme.com",
                "00000000-0000-0000-0000-000000000300",
                "Retiro de producto",
                ts,
                ts,
                ts,
                "recordings/sess-ext-10.webm",
                "job-10",
                "worker_timeout",
                "Tiempo de espera agotado",
                1,
                1,
            ),
            (
                "00000000-0000-0000-0000-000000000011",
                None,
                "00000000-0000-0000-0000-000000000100",
                "Acme Corp",
                "00000000-0000-0000-0000-000000000201",
                "Luis Pérez",
                "luis@acme.com",
                "00000000-0000-0000-0000-000000000300",
                "Retiro de producto",
                ts,
                ts,
                ts,
                "recordings/00000000-0000-0000-0000-000000000011.webm",
                "job-11",
                "invalid_media",
                "Audio demasiado corto",
                0,
                1,
            ),
        ],
    )

    result = rescue.list_failed_sessions(cursor, reconcile=True)

    assert len(reconcile_calls) == 1
    assert reconcile_calls[0]["dry_run"] is False
    assert result["total"] == 2
    assert result["retryableCount"] == 1
    assert result["nonRetryableCount"] == 1
    assert result["reconciliation"]["markedFailed"] == 1
    assert result["reconciliation"]["markedCancelled"] == 2
    assert result["items"][0]["isRetryable"] is True
    assert result["items"][1]["isRetryable"] is False


def test_prepare_re_evaluation_increments_attempt_clears_finished_at_and_loads_turns():
    cursor = PrepareCursor(
        session_row=(
            "00000000-0000-0000-0000-000000000020",
            "sess-ext-20",
            "failed",
            "rubric-v2",
            "recordings/sess-ext-20.webm",
            "user-1",
            "scen-1",
            "client-1",
        ),
        last_job_row=(2, 1),
        turns_rows=[(1, 0, 0, 12000), (2, 1, 12500, 26000)],
    )

    prepared = rescue.prepare_re_evaluation(
        cursor,
        "sess-ext-20",
        blob_inspector=lambda _paths: BlobCheckResult(
            exists=True, blob_path="recordings/sess-ext-20.webm", size_bytes=512000
        ),
    )

    assert prepared["attemptNo"] == 3
    assert prepared["blobPath"] == "recordings/sess-ext-20.webm"
    assert len(prepared["turns"]) == 2
    sqls = [sql for sql, _ in cursor.calls]
    assert any("insert into dbo.analysis_job" in s for s in sqls)
    update_sql = next(s for s in sqls if s.startswith("update dbo.session"))
    assert "status = n'analyzing'" in update_sql
    assert "finished_at = null" in update_sql


def test_prepare_re_evaluation_rejects_non_failed_non_retryable_max_attempts_and_missing_blob():
    # Not failed -> 409
    c_active = PrepareCursor(
        session_row=("00000000-0000-0000-0000-000000000021", None, "analyzing", "r1", None, "u", "s", "c"),
        last_job_row=(1, 1),
    )
    with pytest.raises(HTTPException) as err_active:
        rescue.prepare_re_evaluation(c_active, "00000000-0000-0000-0000-000000000021")
    assert err_active.value.status_code == 409

    # Non-retryable (invalid_media) -> 409
    c_invalid = PrepareCursor(
        session_row=("00000000-0000-0000-0000-000000000022", None, "failed", "r1", "recordings/a.webm", "u", "s", "c"),
        last_job_row=(1, 0),
    )
    with pytest.raises(HTTPException) as err_invalid:
        rescue.prepare_re_evaluation(c_invalid, "00000000-0000-0000-0000-000000000022")
    assert err_invalid.value.status_code == 409

    # Max attempts reached -> 409
    c_max = PrepareCursor(
        session_row=("00000000-0000-0000-0000-000000000023", None, "failed", "r1", "recordings/a.webm", "u", "s", "c"),
        last_job_row=(5, 1),
    )
    with pytest.raises(HTTPException) as err_max:
        rescue.prepare_re_evaluation(c_max, "00000000-0000-0000-0000-000000000023", max_attempts=5)
    assert err_max.value.status_code == 409

    # Missing blob -> 400
    c_blob = PrepareCursor(
        session_row=("00000000-0000-0000-0000-000000000024", None, "failed", "r1", "recordings/a.webm", "u", "s", "c"),
        last_job_row=(1, 1),
    )
    with pytest.raises(HTTPException) as err_blob:
        rescue.prepare_re_evaluation(
            c_blob,
            "00000000-0000-0000-0000-000000000024",
            blob_inspector=lambda _p: BlobCheckResult(exists=False),
        )
    assert err_blob.value.status_code == 400

    # Storage outage -> 503
    with pytest.raises(HTTPException) as err_storage:
        rescue.prepare_re_evaluation(
            c_blob,
            "00000000-0000-0000-0000-000000000024",
            blob_inspector=lambda _p: (_ for _ in ()).throw(BlobInspectionError("Storage unavailable")),
        )
    assert err_storage.value.status_code == 503


def test_http_endpoints_require_master_role_and_dispatch_re_evaluation(monkeypatch):
    @contextmanager
    def fake_db(_conn_str):
        yield object()

    monkeypatch.setattr(main.master_store, "database", fake_db)
    monkeypatch.setattr(main, "SQL_CONN_STR", "fake-sql")
    monkeypatch.setattr(main, "SERVICE_BUS_CONN_STR", "")
    app = main.app
    app.dependency_overrides[main.verify_token] = lambda: {"sub": "actor-1"}
    try:
        client = TestClient(app)

        # Non-master -> 403
        monkeypatch.setattr(
            main.master_store,
            "resolve_user",
            lambda *_a, **_k: (_ for _ in ()).throw(HTTPException(403, "Solo master")),
        )
        assert client.get("/api/master/failed-sessions").status_code == 403
        assert client.post("/api/master/sessions/sess-1/re-evaluate").status_code == 403

        # Master -> 200 list + 202 re-evaluate
        monkeypatch.setattr(
            main.master_store,
            "resolve_user",
            lambda *_a, **_k: {"id": "master-1", "role": "master_config"},
        )
        monkeypatch.setattr(
            main.session_rescue_store,
            "list_failed_sessions",
            lambda *_a, **_k: {
                "items": [],
                "total": 0,
                "retryableCount": 0,
                "nonRetryableCount": 0,
                "limit": 50,
                "offset": 0,
                "reconciliation": {"skipped": False, "scanned": 0, "repairedToCompleted": 0, "markedFailed": 0, "markedCancelled": 0, "errored": 0},
            },
        )
        res_list = client.get("/api/master/failed-sessions")
        assert res_list.status_code == 200
        assert res_list.headers["cache-control"] == "no-store"

        monkeypatch.setattr(
            main.session_rescue_store,
            "prepare_re_evaluation",
            lambda *_a, **_k: {
                "internalId": "00000000-0000-0000-0000-000000000099",
                "sessionId": "sess-99",
                "jobId": "job-99",
                "rubricVersionId": "rubric-1",
                "blobPath": "recordings/sess-99.webm",
                "attemptNo": 2,
                "userId": "u1",
                "scenarioId": "sc1",
                "clientId": "c1",
                "turns": [],
            },
        )
        monkeypatch.setattr(main, "trigger_worker_analysis", AsyncMock(return_value=True))
        res_retry = client.post("/api/master/sessions/sess-99/re-evaluate")
        assert res_retry.status_code == 202
        body = res_retry.json()
        assert body["status"] == "analyzing"
        assert body["attemptNo"] == 2
        assert body["analysisId"] == "job-99"

        # Worker dispatch failure -> 503 and rolls status back to failed
        dispatch_failed_calls = []
        monkeypatch.setattr(main, "trigger_worker_analysis", AsyncMock(return_value=False))
        monkeypatch.setattr(
            main,
            "_mark_session_dispatch_failed",
            lambda sid, jid, reason: dispatch_failed_calls.append((sid, jid, reason)),
        )
        res_fail = client.post("/api/master/sessions/sess-99/re-evaluate")
        assert res_fail.status_code == 503
        assert len(dispatch_failed_calls) == 1
    finally:
        app.dependency_overrides.pop(main.verify_token, None)
