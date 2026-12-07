"""Unit and contract tests for the on-demand session lifecycle reconciler (Step 2)."""

from datetime import datetime, timezone
import re
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import session_reconciler as reconciler
from scripts import reconcile_sessions as cli


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


class ReconcilerCursor:
    """In-memory SQL cursor double that tracks writes and returns controlled rows."""

    def __init__(
        self,
        *,
        candidates=None,
        lock_result=0,
        reports_by_session=None,
        existing_jobs_by_session=None,
        updated_job_rows=1,
        locked_status_override=None,
    ):
        self.candidates = list(candidates or [])
        self.lock_result = lock_result
        self.reports_by_session = dict(reports_by_session or {})
        self.existing_jobs_by_session = dict(existing_jobs_by_session or {})
        self.updated_job_rows = updated_job_rows
        self.locked_status_override = dict(locked_status_override or {})
        self.calls = []
        self.rowcount = 0
        self._row = None
        self._rows = []

    def execute(self, sql, *params):
        q = _normalized(sql)
        self.calls.append((q, params))
        self.rowcount = 0
        self._row = None
        self._rows = []

        if "sp_getapplock" in q:
            self._row = (self.lock_result,)
        elif "if @@trancount = 0" in q:
            pass
        elif "from dbo.session s" in q and "select top (?)" in q:
            self._rows = list(self.candidates)
        elif "from dbo.session with (updlock, holdlock)" in q:
            sid = params[0]
            match = next((r for r in self.candidates if str(r[0]) == sid), None)
            if match is not None:
                status = self.locked_status_override.get(sid, match[2])
                self._row = (status, match[4])
        elif "from dbo.report" in q:
            sid = params[0]
            ts = self.reports_by_session.get(sid)
            self._row = (ts,) if ts is not None else None
        elif "select top 1 id from dbo.analysis_job" in q:
            sid = params[0]
            job_id = self.existing_jobs_by_session.get(sid)
            self._row = (job_id,) if job_id is not None else None
        elif q.startswith("update dbo.analysis_job"):
            self.rowcount = self.updated_job_rows
        elif q.startswith("update dbo.session") or q.startswith("update dbo.schedule") or q.startswith("insert into dbo.analysis_job"):
            self.rowcount = 1
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def fetchone(self):
        return self._row

    def fetchall(self):
        return list(self._rows)


def test_candidate_blob_paths_deduplicates_in_priority_order():
    assert reconciler.candidate_blob_paths("uuid-1", "ext-1", "recordings/custom.webm") == (
        "recordings/custom.webm",
        "recordings/ext-1.webm",
        "recordings/uuid-1.webm",
    )
    assert reconciler.candidate_blob_paths("uuid-1", "uuid-1", None) == ("recordings/uuid-1.webm",)


def test_analyzing_with_existing_current_report_repairs_to_completed_without_blob_call():
    report_ts = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    cursor = ReconcilerCursor(
        candidates=[("sess-1", "ext-1", "analyzing", "rubric-1", None)],
        reports_by_session={"sess-1": report_ts},
    )
    blob_calls = []

    def fail_if_called(paths):
        blob_calls.append(tuple(paths))
        raise AssertionError("No debería consultar Blob si ya existe reporte vigente")

    summary = reconciler.reconcile_stale_sessions(cursor, blob_inspector=fail_if_called)

    assert summary["repairedToCompleted"] == 1
    assert summary["markedFailed"] == 0
    assert summary["markedCancelled"] == 0
    assert blob_calls == []
    sqls = [sql for sql, _ in cursor.calls]
    assert any("update dbo.session set status = n'completed'" in s for s in sqls)
    assert any("update dbo.analysis_job set status = n'completed'" in s for s in sqls)


def test_analyzing_without_report_and_with_blob_marks_failed_and_retryable():
    cursor = ReconcilerCursor(
        candidates=[("sess-2", "ext-2", "analyzing", "rubric-1", None)],
        updated_job_rows=1,
    )

    def inspector(paths):
        assert "recordings/ext-2.webm" in paths
        return reconciler.BlobCheckResult(exists=True, blob_path="recordings/ext-2.webm", size_bytes=204800)

    summary = reconciler.reconcile_stale_sessions(cursor, blob_inspector=inspector)

    assert summary["markedFailed"] == 1
    assert summary["changes"][0]["reason"] == "worker_timeout"
    assert summary["changes"][0]["isRetryable"] is True
    assert summary["changes"][0]["blobPath"] == "recordings/ext-2.webm"

    session_update = next((sql, params) for sql, params in cursor.calls if sql.startswith("update dbo.session"))
    assert "status = n'failed'" in session_update[0]
    assert "finished_at = sysutcdatetime()" in session_update[0]
    assert session_update[1][0] == "recordings/ext-2.webm"

    job_update = next((sql, params) for sql, params in cursor.calls if sql.startswith("update dbo.analysis_job"))
    assert "failure_code = n'worker_timeout'" in job_update[0]
    assert job_update[1][1] == 1  # is_retryable = 1


def test_analyzing_without_report_and_without_blob_inserts_non_retryable_failed_job_if_missing():
    cursor = ReconcilerCursor(
        candidates=[("sess-3", None, "analyzing", "rubric-1", None)],
        updated_job_rows=0,  # forces fallback INSERT into dbo.analysis_job
    )

    summary = reconciler.reconcile_stale_sessions(
        cursor,
        blob_inspector=lambda _paths: reconciler.BlobCheckResult(exists=False),
    )

    assert summary["markedFailed"] == 1
    assert summary["changes"][0]["hasRecording"] is False
    assert summary["changes"][0]["isRetryable"] is False
    job_insert = next((sql, params) for sql, params in cursor.calls if sql.startswith("insert into dbo.analysis_job"))
    assert "n'worker_timeout'" in job_insert[0]
    assert job_insert[1][4] == 0  # is_retryable = 0


def test_created_with_valid_blob_marks_failed_for_master_rescue():
    cursor = ReconcilerCursor(
        candidates=[("sess-4", "ext-4", "created", "rubric-1", None)],
    )

    summary = reconciler.reconcile_stale_sessions(
        cursor,
        blob_inspector=lambda _paths: reconciler.BlobCheckResult(
            exists=True, blob_path="recordings/ext-4.webm", size_bytes=102400
        ),
    )

    assert summary["markedFailed"] == 1
    assert summary["markedCancelled"] == 0
    assert summary["changes"][0]["reason"] == "upload_unfinalized"
    assert summary["changes"][0]["isRetryable"] is True
    job_insert = next((sql, params) for sql, params in cursor.calls if sql.startswith("insert into dbo.analysis_job"))
    assert "n'upload_unfinalized'" in job_insert[0]


def test_created_without_blob_marks_cancelled_and_releases_pending_schedule():
    cursor = ReconcilerCursor(
        candidates=[("sess-5", "ext-5", "created", "rubric-1", None)],
    )

    summary = reconciler.reconcile_stale_sessions(
        cursor,
        blob_inspector=lambda _paths: reconciler.BlobCheckResult(exists=False),
    )

    assert summary["markedCancelled"] == 1
    assert summary["markedFailed"] == 0
    assert summary["changes"][0]["toStatus"] == "cancelled"
    sqls = [sql for sql, _ in cursor.calls]
    assert any("status = n'cancelled'" in s and "idempotency_key like n'schedule:%'" in s for s in sqls)
    assert any("update dbo.schedule set session_id = null" in s and "status = n'scheduled'" in s for s in sqls)


def test_blob_inspection_error_skips_session_instead_of_falsely_cancelling():
    cursor = ReconcilerCursor(
        candidates=[("sess-6", "ext-6", "created", "rubric-1", None)],
    )

    def broken_inspector(_paths):
        raise reconciler.BlobInspectionError("Timeout consultando Azure Blob")

    summary = reconciler.reconcile_stale_sessions(cursor, blob_inspector=broken_inspector)

    assert summary["scanned"] == 1
    assert summary["errored"] == 1
    assert summary["markedCancelled"] == 0
    assert summary["markedFailed"] == 0
    assert summary["errors"][0]["sessionId"] == "sess-6"
    assert not any(sql.startswith("update ") or sql.startswith("insert ") for sql, _ in cursor.calls)


def test_dry_run_never_writes_to_database():
    cursor = ReconcilerCursor(
        candidates=[
            ("sess-7", "ext-7", "created", "rubric-1", None),
            ("sess-8", "ext-8", "analyzing", "rubric-1", None),
        ],
    )

    summary = reconciler.reconcile_stale_sessions(
        cursor,
        blob_inspector=lambda _paths: reconciler.BlobCheckResult(exists=False),
        dry_run=True,
    )

    assert summary["dryRun"] is True
    assert summary["markedCancelled"] == 1
    assert summary["markedFailed"] == 1
    assert not any(
        sql.startswith("update ") or sql.startswith("insert ") or "sp_getapplock" in sql
        for sql, _ in cursor.calls
    )


def test_lock_contention_returns_skipped_cleanly():
    cursor = ReconcilerCursor(
        candidates=[("sess-9", None, "created", "rubric-1", None)],
        lock_result=-1,
    )

    summary = reconciler.reconcile_stale_sessions(
        cursor,
        blob_inspector=lambda _paths: reconciler.BlobCheckResult(exists=False),
    )

    assert summary["skipped"] is True
    assert summary["skipReason"] == "already_running"
    assert summary["scanned"] == 0


def test_cli_dry_run_rolls_back_and_apply_commits(monkeypatch, capsys):
    class FakeConn:
        def __init__(self):
            self.timeout = 0
            self.commits = 0
            self.rollbacks = 0
            self.closed = False

        def cursor(self):
            class FakeCur:
                def execute(self, *_args):
                    pass

                def fetchone(self):
                    return (5, "sqldb-voxready")

            return FakeCur()

        def commit(self):
            self.commits += 1

        def rollback(self):
            self.rollbacks += 1

        def close(self):
            self.closed = True

    conn_dry = FakeConn()
    monkeypatch.setattr(cli, "_connect", lambda: conn_dry)
    monkeypatch.setattr(
        cli,
        "reconcile_stale_sessions",
        lambda *_args, **kwargs: {"dryRun": kwargs["dry_run"], "skipped": False, "scanned": 0},
    )
    assert cli.main(["--dry-run"]) == 0
    assert conn_dry.rollbacks == 1 and conn_dry.commits == 0 and conn_dry.closed

    conn_apply = FakeConn()
    monkeypatch.setattr(cli, "_connect", lambda: conn_apply)
    assert cli.main(["--apply"]) == 0
    assert conn_apply.commits == 1 and conn_apply.rollbacks == 0 and conn_apply.closed
    assert "sqldb-voxready" in capsys.readouterr().out
