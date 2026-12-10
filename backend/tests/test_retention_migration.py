"""Tests for additive dbo.retention_policy and session media-purge migration (GDPR-05 / GDPR-09a)."""

import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import retention_migration


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


def test_retention_migration_is_additive_idempotent_and_guards_data():
    combined = "\n".join(retention_migration.RETENTION_SCHEMA_STEPS)
    norm = _normalized(combined)

    assert "drop table" not in norm
    assert "truncate table" not in norm
    assert "delete from dbo.retention_policy" not in norm
    assert "delete from dbo.session" not in norm
    assert "with nocheck" not in norm

    for code in ("51020", "51021", "51022", "51023", "51024", "51025", "51026", "51027", "51028"):
        assert f"throw {code}" in norm

    for check_name in retention_migration.REQUIRED_RETENTION_CHECKS:
        assert f"add constraint {check_name.lower()}" in norm
        assert f"name = n'{check_name.lower()}'" in norm

    assert "create unique index ux_retention_policy_client_current" in norm
    assert "where is_current = 1" in norm
    assert "create unique index ux_retention_policy_client_version" in norm
    assert "on dbo.retention_policy (client_id, version_label)" in norm

    assert "alter table dbo.session add media_purged_at datetime2 null" in norm
    assert "alter table dbo.session add media_purge_reason nvarchar(30) null" in norm
    assert "add constraint ck_session_media_purge_reason" in norm
    assert "create index ix_session_retention_pending" in norm
    assert "alter table dbo.labeling_case add evidence_purged_at datetime2 null" in norm
    assert "create index ix_labeling_case_evidence_pending" in norm


def test_migrate_executes_every_step_in_order():
    cursor = MagicMock()
    retention_migration.migrate(cursor)
    assert cursor.execute.call_count == len(retention_migration.RETENTION_SCHEMA_STEPS)


class FakeRetentionVerifyCursor:
    def __init__(
        self,
        *,
        missing_column=None,
        term_days_nullable=True,
        broken_check=None,
        untrusted_check=None,
        current_idx=(True, False, "([is_current]=(1))"),
        version_idx=(True, False, None),
        missing_session_col=None,
        broken_session_check=False,
        broken_session_idx=False,
        has_labeling_case=True,
        missing_evidence_col=False,
        broken_evidence_idx=False,
    ):
        self.missing_column = missing_column
        self.term_days_nullable = term_days_nullable
        self.broken_check = broken_check
        self.untrusted_check = untrusted_check
        self.current_idx = current_idx
        self.version_idx = version_idx
        self.missing_session_col = missing_session_col
        self.broken_session_check = broken_session_check
        self.broken_session_idx = broken_session_idx
        self.has_labeling_case = has_labeling_case
        self.missing_evidence_col = missing_evidence_col
        self.broken_evidence_idx = broken_evidence_idx
        self._rows = []
        self._row = None

    def execute(self, sql, *params):
        q = _normalized(sql)
        self._rows = []
        self._row = None

        if "from sys.columns" in q and "dbo.retention_policy" in q:
            cols = [
                ("id", "uniqueidentifier", False),
                ("client_id", "uniqueidentifier", False),
                ("keep", "nvarchar", False),
                ("term_days", "int", self.term_days_nullable),
                ("version_label", "nvarchar", False),
                ("is_current", "bit", False),
                ("effective_from", "datetime2", False),
                ("created_by", "uniqueidentifier", False),
                ("created_at", "datetime2", False),
                ("updated_at", "datetime2", False),
            ]
            self._rows = [c for c in cols if c[0] != self.missing_column]
        elif "from sys.check_constraints" in q and "dbo.retention_policy" in q:
            name = params[0]
            if name == self.broken_check:
                self._row = None
            elif name == self.untrusted_check:
                self._row = (0, 1)
            else:
                self._row = (0, 0)
        elif "from sys.indexes" in q and "dbo.retention_policy" in q:
            rows = []
            if self.current_idx is not None:
                rows.append(("UX_retention_policy_client_current", *self.current_idx))
            if self.version_idx is not None:
                rows.append(("UX_retention_policy_client_version", *self.version_idx))
            self._rows = rows
        elif "from sys.columns" in q and "dbo.session" in q:
            cols = [
                ("media_purged_at", "datetime2", True),
                ("media_purge_reason", "nvarchar", True),
            ]
            self._rows = [c for c in cols if c[0] != self.missing_session_col]
        elif "from sys.check_constraints" in q and "dbo.session" in q:
            self._row = None if self.broken_session_check else (0, 0)
        elif "from sys.indexes" in q and "dbo.session" in q:
            self._row = None if self.broken_session_idx else (0, "([is_deleted]=(0) AND [media_purged_at] IS NULL)")
        elif q.startswith("select object_id(n'dbo.labeling_case'"):
            self._row = (12345,) if self.has_labeling_case else (None,)
        elif "from sys.columns" in q and "dbo.labeling_case" in q:
            self._row = None if self.missing_evidence_col else ("datetime2", True)
        elif "from sys.indexes" in q and "dbo.labeling_case" in q:
            self._row = None if self.broken_evidence_idx else (
                0,
                "([evidence_purged_at] IS NULL AND [recording_evidence_path] IS NOT NULL)",
            )
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._row


def test_verify_accepts_valid_retention_schema():
    cursor = FakeRetentionVerifyCursor()
    retention_migration.verify(cursor, RuntimeError)


@pytest.mark.parametrize(
    "kwargs,expected_fragment",
    [
        ({"missing_column": "term_days"}, "term_days"),
        ({"term_days_nullable": False}, "admitir NULL"),
        ({"broken_check": "CK_retention_policy_term_days"}, "CK_retention_policy_term_days"),
        ({"untrusted_check": "CK_retention_policy_keep"}, "CK_retention_policy_keep"),
        ({"current_idx": None}, "UX_retention_policy_client_current"),
        ({"current_idx": (True, False, "")}, "UX_retention_policy_client_current"),
        ({"version_idx": None}, "UX_retention_policy_client_version"),
        ({"version_idx": (False, False, None)}, "UX_retention_policy_client_version"),
        ({"missing_session_col": "media_purged_at"}, "media_purged_at"),
        ({"missing_session_col": "media_purge_reason"}, "media_purge_reason"),
        ({"broken_session_check": True}, "CK_session_media_purge_reason"),
        ({"broken_session_idx": True}, "IX_session_retention_pending"),
        ({"missing_evidence_col": True}, "evidence_purged_at"),
        ({"broken_evidence_idx": True}, "IX_labeling_case_evidence_pending"),
    ],
)
def test_verify_rejects_invalid_retention_schema(kwargs, expected_fragment):
    cursor = FakeRetentionVerifyCursor(**kwargs)
    with pytest.raises(RuntimeError, match=expected_fragment):
        retention_migration.verify(cursor, RuntimeError)


def test_prepare_azure_database_wires_retention_migration_after_labeling():
    script_source = (BACKEND_DIR / "scripts" / "prepare_azure_database.py").read_text(encoding="utf-8")
    assert "from retention_migration import migrate as migrate_retention, verify as verify_retention" in script_source
    assert script_source.index("migrate_labeling(cursor)") < script_source.index("migrate_retention(cursor)")
    assert "verify_retention(cursor, SeedError)" in script_source
