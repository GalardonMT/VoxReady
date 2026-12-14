"""Unit tests for dbo.session_body_baseline additive migration, verifier, and URL helpers."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import baseline_migration
import baseline_store
from services import worker_client


class _MigrationCursor:
    def __init__(self, *, missing_table=False, missing_column=None, untrusted_check=None, missing_index=None):
        self.executed: list[str] = []
        self.missing_table = missing_table
        self.missing_column = missing_column
        self.untrusted_check = untrusted_check
        self.missing_index = missing_index
        self._next_row = None

    def execute(self, sql: str, *params):
        self.executed.append(sql)
        q = " ".join(sql.split()).lower()
        if "select object_id(n'dbo.session_body_baseline'" in q:
            self._next_row = (None,) if self.missing_table else (12345,)
        elif "select col_length(n'dbo.session_body_baseline'" in q:
            col = params[0] if params else ""
            self._next_row = (None,) if col == self.missing_column else (16,)
        elif "from sys.foreign_keys" in q:
            self._next_row = (0, 0)
        elif "from sys.check_constraints" in q:
            name = params[0] if params else ""
            self._next_row = (0, 1) if name == self.untrusted_check else (0, 0)
        elif "from sys.indexes" in q:
            name = params[0] if params else ""
            if name == self.missing_index:
                self._next_row = None
            else:
                expected_unique = 1 if name == "UQ_session_body_baseline_session" else 0
                self._next_row = (expected_unique, 0)
        else:
            self._next_row = None

    def fetchone(self):
        return self._next_row


def test_baseline_migration_is_additive_and_never_alters_session_table():
    cursor = _MigrationCursor()
    baseline_migration.migrate(cursor)
    assert len(cursor.executed) == len(baseline_migration.BASELINE_SCHEMA_STEPS)
    joined = "\n".join(cursor.executed).lower()
    assert "create table dbo.session_body_baseline" in joined
    assert "alter table dbo.session " not in joined
    assert "uq_session_body_baseline_session" in joined
    assert "fk_session_body_baseline_session" in joined
    assert "fk_session_body_baseline_client" in joined


def test_baseline_verify_passes_and_catches_missing_objects():
    ok_cursor = _MigrationCursor()
    baseline_migration.verify(ok_cursor, error_cls=ValueError)

    with pytest.raises(ValueError, match="dbo.session_body_baseline"):
        baseline_migration.verify(_MigrationCursor(missing_table=True), error_cls=ValueError)

    with pytest.raises(ValueError, match="baseline_metrics_json"):
        baseline_migration.verify(
            _MigrationCursor(missing_column="baseline_metrics_json"),
            error_cls=ValueError,
        )

    with pytest.raises(ValueError, match="CK_session_body_baseline_status"):
        baseline_migration.verify(
            _MigrationCursor(untrusted_check="CK_session_body_baseline_status"),
            error_cls=ValueError,
        )

    with pytest.raises(ValueError, match="UQ_session_body_baseline_session"):
        baseline_migration.verify(
            _MigrationCursor(missing_index="UQ_session_body_baseline_session"),
            error_cls=ValueError,
        )


def test_baseline_blob_path_canonicalizes_uuid_and_rejects_traversal():
    upper = "46662FBC-0E5F-46D9-8491-03EC47DAE33B"
    assert baseline_store.baseline_blob_path(upper) == f"baselines/{upper.lower()}.webm"
    with pytest.raises(ValueError):
        baseline_store.baseline_blob_path("../recordings/evil")


def test_resolve_worker_baseline_url_derives_from_worker_internal_url(monkeypatch):
    monkeypatch.delenv("WORKER_BASELINE_URL", raising=False)
    monkeypatch.setenv("WORKER_INTERNAL_URL", "https://ca-analysis-worker.internal/analyze")
    assert worker_client.resolve_worker_baseline_url() == "https://ca-analysis-worker.internal/analyze-baseline"

    monkeypatch.setenv("WORKER_BASELINE_URL", "https://custom-worker.internal/analyze-baseline")
    assert worker_client.resolve_worker_baseline_url() == "https://custom-worker.internal/analyze-baseline"
