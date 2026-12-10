"""Tests for additive dbo.retention_policy migration and verification (GDPR-05)."""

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
    assert "with nocheck" not in norm

    assert "throw 51020" in norm
    assert "throw 51021" in norm
    assert "throw 51022" in norm
    assert "throw 51023" in norm
    assert "throw 51024" in norm
    assert "throw 51025" in norm
    assert "throw 51026" in norm

    for check_name in retention_migration.REQUIRED_RETENTION_CHECKS:
        assert f"add constraint {check_name.lower()}" in norm
        assert f"name = n'{check_name.lower()}'" in norm

    assert "create unique index ux_retention_policy_client_current" in norm
    assert "where is_current = 1" in norm
    assert "create unique index ux_retention_policy_client_version" in norm
    assert "on dbo.retention_policy (client_id, version_label)" in norm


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
    ):
        self.missing_column = missing_column
        self.term_days_nullable = term_days_nullable
        self.broken_check = broken_check
        self.untrusted_check = untrusted_check
        self.current_idx = current_idx
        self.version_idx = version_idx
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
            if self.current_idx is not None:
                rows.append(("UX_retention_policy_client_current", *self.current_idx))
            if self.version_idx is not None:
                rows.append(("UX_retention_policy_client_version", *self.version_idx))
            self._rows = rows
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
    ],
)
def test_verify_rejects_invalid_retention_schema(kwargs, expected_fragment):
    cursor = FakeRetentionVerifyCursor(**kwargs)
    with pytest.raises(RuntimeError, match=expected_fragment):
        retention_migration.verify(cursor, RuntimeError)


def test_prepare_azure_database_wires_retention_migration_and_verify():
    script_source = (BACKEND_DIR / "scripts" / "prepare_azure_database.py").read_text(encoding="utf-8")
    assert "from retention_migration import migrate as migrate_retention, verify as verify_retention" in script_source
    assert "migrate_retention(cursor)" in script_source
    assert "verify_retention(cursor, SeedError)" in script_source
