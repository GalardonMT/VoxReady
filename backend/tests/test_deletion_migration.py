"""Tests for additive dbo.deletion_request migration and verification (GDPR-11)."""

import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import deletion_migration


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


def test_deletion_migration_is_additive_idempotent_and_guards_data():
    combined = "\n".join(deletion_migration.DELETION_SCHEMA_STEPS)
    norm = _normalized(combined)

    assert "drop table" not in norm
    assert "truncate table" not in norm
    assert "delete from dbo.deletion_request" not in norm
    assert "with nocheck" not in norm

    for code in ("51030", "51031", "51032", "51033", "51034", "51035", "51036"):
        assert f"throw {code}" in norm

    assert "alter table dbo.deletion_request add scope nvarchar(30) not null" in norm
    assert "alter table dbo.deletion_request add resolution_note nvarchar(500) null" in norm
    assert "alter table dbo.deletion_request add execution_summary_json nvarchar(max) null" in norm

    for check_name in deletion_migration.REQUIRED_DELETION_CHECKS:
        assert f"add constraint {check_name.lower()}" in norm
        assert f"name = n'{check_name.lower()}'" in norm

    assert "create unique index ux_deletion_request_pending_user_scope" in norm
    assert "create unique index ux_deletion_request_pending_session" in norm
    assert "create index ix_deletion_request_subject_requested" in norm


def test_migrate_executes_every_step_in_order():
    cursor = MagicMock()
    deletion_migration.migrate(cursor)
    assert cursor.execute.call_count == len(deletion_migration.DELETION_SCHEMA_STEPS)


class FakeDeletionVerifyCursor:
    def __init__(
        self,
        *,
        missing_column=None,
        scope_nullable=False,
        broken_check=None,
        untrusted_check=None,
        user_scope_idx=(True, False, "([status]=N'pending' AND [session_id] IS NULL)"),
        session_idx=(True, False, "([status]=N'pending' AND [session_id] IS NOT NULL)"),
        subject_idx=(False, False, None),
    ):
        self.missing_column = missing_column
        self.scope_nullable = scope_nullable
        self.broken_check = broken_check
        self.untrusted_check = untrusted_check
        self.user_scope_idx = user_scope_idx
        self.session_idx = session_idx
        self.subject_idx = subject_idx
        self._rows = []
        self._row = None

    def execute(self, sql, *params):
        q = _normalized(sql)
        self._rows = []
        self._row = None

        if "from sys.columns" in q and "dbo.deletion_request" in q:
            cols = [
                ("id", "uniqueidentifier", False),
                ("client_id", "uniqueidentifier", False),
                ("subject_user_id", "uniqueidentifier", False),
                ("session_id", "uniqueidentifier", True),
                ("scope", "nvarchar", self.scope_nullable),
                ("reason", "nvarchar", True),
                ("status", "nvarchar", False),
                ("requested_at", "datetime2", False),
                ("processed_at", "datetime2", True),
                ("processed_by", "uniqueidentifier", True),
                ("resolution_note", "nvarchar", True),
                ("execution_summary_json", "nvarchar", True),
                ("created_at", "datetime2", False),
                ("updated_at", "datetime2", False),
            ]
            self._rows = [c for c in cols if c[0] != self.missing_column]
        elif "from sys.check_constraints" in q:
            name = params[0]
            if name == self.broken_check:
                self._row = None
            elif name == self.untrusted_check:
                self._row = (0, 1)
            else:
                self._row = (0, 0)
        elif "from sys.indexes" in q:
            rows = []
            if self.user_scope_idx is not None:
                rows.append(("UX_deletion_request_pending_user_scope", *self.user_scope_idx))
            if self.session_idx is not None:
                rows.append(("UX_deletion_request_pending_session", *self.session_idx))
            if self.subject_idx is not None:
                rows.append(("IX_deletion_request_subject_requested", *self.subject_idx))
            self._rows = rows
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._row


def test_verify_accepts_valid_deletion_schema():
    cursor = FakeDeletionVerifyCursor()
    deletion_migration.verify(cursor, RuntimeError)


@pytest.mark.parametrize(
    "kwargs,expected_fragment",
    [
        ({"missing_column": "scope"}, "scope"),
        ({"missing_column": "resolution_note"}, "resolution_note"),
        ({"missing_column": "execution_summary_json"}, "execution_summary_json"),
        ({"scope_nullable": True}, "NOT NULL"),
        ({"broken_check": "CK_deletion_request_status"}, "CK_deletion_request_status"),
        ({"untrusted_check": "CK_deletion_request_processed"}, "CK_deletion_request_processed"),
        ({"user_scope_idx": None}, "UX_deletion_request_pending_user_scope"),
        ({"session_idx": None}, "UX_deletion_request_pending_session"),
        ({"subject_idx": None}, "IX_deletion_request_subject_requested"),
    ],
)
def test_verify_rejects_invalid_deletion_schema(kwargs, expected_fragment):
    cursor = FakeDeletionVerifyCursor(**kwargs)
    with pytest.raises(RuntimeError, match=expected_fragment):
        deletion_migration.verify(cursor, RuntimeError)


def test_prepare_azure_database_wires_deletion_migration_and_verify():
    script_source = (BACKEND_DIR / "scripts" / "prepare_azure_database.py").read_text(encoding="utf-8")
    assert "from deletion_migration import migrate as migrate_deletion, verify as verify_deletion" in script_source
    assert "migrate_deletion(cursor)" in script_source
    assert "verify_deletion(cursor, SeedError)" in script_source
