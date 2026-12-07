"""Contract and metadata verification tests for session lifecycle migration (Step 1)."""

import re
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import session_lifecycle_migration as lifecycle


class SchemaError(Exception):
    pass


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


def test_migration_is_additive_idempotent_and_defines_canonical_states():
    full_sql = _normalized("\n".join(lifecycle.SESSION_LIFECYCLE_SCHEMA_STEPS))

    assert "drop " not in full_sql
    assert "delete " not in full_sql
    assert "col_length(n'dbo.session', n'recording_blob_path') is null" in full_sql
    assert "col_length(n'dbo.session', n'recording_uploaded_at') is null" in full_sql
    assert "col_length(n'dbo.analysis_job', n'failure_code') is null" in full_sql
    assert "col_length(n'dbo.analysis_job', n'is_retryable') is null" in full_sql
    assert "col_length(n'dbo.analysis_job', n'attempt_no') is null" in full_sql

    # Normalizes legacy aliases before adding trusted CHECK constraints.
    norm_sql = _normalized("\n".join(lifecycle.SESSION_LIFECYCLE_NORMALIZATION_STEPS))
    assert "in (n'processing', n'analyzing') then n'analyzing'" in norm_sql
    assert "in (n'canceled', n'cancelled') then n'cancelled'" in norm_sql
    assert "throw 51001" in norm_sql
    assert "throw 51002" in norm_sql

    # Trusted CHECK constraints use canonical double-l 'cancelled'.
    constraint_sql = _normalized("\n".join(lifecycle.SESSION_LIFECYCLE_CONSTRAINT_STEPS))
    assert "alter table dbo.session with check add constraint ck_session_status" in constraint_sql
    assert "check (status in (n'created', n'analyzing', n'cancelled', n'failed', n'completed'))" in constraint_sql
    assert "n'processing'" not in constraint_sql
    assert "n'canceled'" not in constraint_sql
    assert "alter table dbo.analysis_job with check add constraint ck_analysis_job_attempt_no" in constraint_sql
    assert "check (attempt_no >= 1)" in constraint_sql

    # Filtered index for on-demand reconciliation and Master rescue view.
    index_sql = _normalized("\n".join(lifecycle.SESSION_LIFECYCLE_INDEX_STEPS))
    assert "create index ix_session_status_updated" in index_sql
    assert "on dbo.session (status, updated_at)" in index_sql
    assert "where is_deleted = 0" in index_sql


def test_migrate_executes_every_step_in_declared_order():
    executed = []

    class RecordingCursor:
        def execute(self, sql):
            executed.append(sql)

    lifecycle.migrate(RecordingCursor())
    assert tuple(executed) == lifecycle.SESSION_LIFECYCLE_SCHEMA_STEPS


class MetadataCursor:
    def __init__(
        self,
        *,
        missing_column=None,
        bad_column_spec=None,
        bad_status_check=False,
        status_check_definition=None,
        bad_attempt_check=False,
        bad_index=False,
        index_filter="([is_deleted]=(0))",
        index_columns=None,
    ):
        self.missing_column = missing_column
        self.bad_column_spec = bad_column_spec
        self.bad_status_check = bad_status_check
        self.status_check_definition = status_check_definition or (
            "([status]=N'completed' OR [status]=N'failed' OR [status]=N'cancelled' "
            "OR [status]=N'analyzing' OR [status]=N'created')"
        )
        self.bad_attempt_check = bad_attempt_check
        self.bad_index = bad_index
        self.index_filter = index_filter
        self.index_columns = index_columns or [
            ("status", 1, False, 1),
            ("updated_at", 2, False, 2),
            ("client_id", 0, True, 3),
            ("user_id", 0, True, 4),
            ("external_session_id", 0, True, 5),
            ("recording_blob_path", 0, True, 6),
            ("finished_at", 0, True, 7),
        ]
        self._row = None
        self._rows = []

    def execute(self, sql, *params):
        query = _normalized(sql)
        if "select col_length" in query:
            table = params[0].removeprefix("dbo.")
            column = params[1]
            self._row = (None if (table, column) == self.missing_column else 16,)
        elif "from sys.columns" in query:
            table = params[0].removeprefix("dbo.")
            column = params[1]
            spec = lifecycle.EXPECTED_COLUMNS[table][column]
            if (table, column) == self.bad_column_spec:
                self._row = ("varchar", not spec[1])
            else:
                self._row = spec
        elif "from sys.check_constraints" in query and "ck_session_status" in query:
            if self.bad_status_check:
                self._row = (0, 1, self.status_check_definition)
            else:
                self._row = (0, 0, self.status_check_definition)
        elif "from sys.check_constraints" in query and "ck_analysis_job_attempt_no" in query:
            self._row = None if self.bad_attempt_check else (0, 0, "([attempt_no]>=(1))")
        elif "from sys.indexes i" in query:
            self._rows = list(self.index_columns)
        elif "from sys.indexes" in query:
            if self.bad_index:
                self._row = (1, 0, 1, self.index_filter)
            else:
                self._row = (0, 0, 1, self.index_filter)
        else:
            raise AssertionError(f"Unexpected verification SQL: {sql}")
        return self

    def fetchone(self):
        return self._row

    def fetchall(self):
        return list(self._rows)


def test_verify_accepts_valid_metadata():
    lifecycle.verify(MetadataCursor(), SchemaError)


@pytest.mark.parametrize(
    "kwargs,match",
    [
        ({"missing_column": ("session", "recording_blob_path")}, r"session\.recording_blob_path"),
        ({"missing_column": ("analysis_job", "is_retryable")}, r"analysis_job\.is_retryable"),
        ({"bad_column_spec": ("analysis_job", "attempt_no")}, r"analysis_job\.attempt_no"),
        ({"bad_status_check": True}, "CK_session_status"),
        (
            {
                "status_check_definition": (
                    "([status]=N'created' OR [status]=N'analyzing' "
                    "OR [status]=N'canceled' OR [status]=N'failed' OR [status]=N'completed')"
                )
            },
            "estados canónicos",
        ),
        (
            {
                "status_check_definition": (
                    "([status]=N'created' OR [status]=N'analyzing' OR [status]=N'processing' "
                    "OR [status]=N'cancelled' OR [status]=N'failed' OR [status]=N'completed')"
                )
            },
            "estados canónicos",
        ),
        ({"bad_attempt_check": True}, "CK_analysis_job_attempt_no"),
        ({"bad_index": True}, "IX_session_status_updated"),
        ({"index_filter": "([status]=N'failed')"}, "filtro del índice"),
        (
            {
                "index_columns": [
                    ("updated_at", 1, False, 1),
                    ("status", 2, False, 2),
                    ("client_id", 0, True, 3),
                ]
            },
            "columnas del índice",
        ),
    ],
)
def test_verify_rejects_invalid_schema(kwargs, match):
    with pytest.raises(SchemaError, match=match):
        lifecycle.verify(MetadataCursor(**kwargs), SchemaError)


def test_prepare_and_dockerfile_wire_session_lifecycle_migration():
    prepare_src = (BACKEND_DIR / "scripts" / "prepare_azure_database.py").read_text(encoding="utf-8")
    assert "from session_lifecycle_migration import" in prepare_src
    assert "migrate_session_lifecycle(cursor)" in prepare_src
    assert "verify_session_lifecycle(cursor, SeedError)" in prepare_src

    dockerfile_path = BACKEND_DIR / "Dockerfile"
    if dockerfile_path.exists():
        dockerfile_src = dockerfile_path.read_text(encoding="utf-8")
        assert "session_lifecycle_migration.py" in dockerfile_src
