"""Contract and metadata verification tests for UK GDPR consent migration (GDPR-01)."""

import re
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import consent_migration as cm


class SchemaError(Exception):
    pass


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


def test_consent_migration_is_additive_idempotent_and_guards_completeness():
    full_sql = _normalized("\n".join(cm.CONSENT_SCHEMA_STEPS))

    assert "delete " not in full_sql
    assert "col_length(n'dbo.consent', n'client_id') is null" in full_sql
    assert "col_length(n'dbo.consent', n'retention_keep') is null" in full_sql
    assert "col_length(n'dbo.consent', n'retention_term_days') is null" in full_sql
    assert "col_length(n'dbo.consent', n'ip_hash') is null" in full_sql
    assert "col_length(n'dbo.consent', n'user_agent') is null" in full_sql

    assert "add constraint fk_consent_client foreign key (client_id) references dbo.client(id)" in full_sql
    assert "add constraint ck_consent_both_accepted check (accept_recording = 1 and acknowledge_deletion = 1)" in full_sql
    assert "add constraint ck_consent_policy_version" in full_sql
    assert "add constraint ck_consent_retention_keep" in full_sql
    assert "create index ix_consent_client_user" in full_sql

    # Extends CK_session_status to allow 'consented' alongside canonical states.
    status_sql = _normalized("\n".join(cm.CONSENT_SESSION_STATUS_STEPS))
    assert "n'created', n'consented', n'analyzing', n'canceled', n'failed', n'completed'" in status_sql
    assert "with check add constraint ck_session_status" in status_sql
    assert status_sql.index("drop constraint ck_session_status") < status_sql.index("update dbo.session")
    assert "n'cancelled') then n'canceled'" in status_sql


def test_migrate_executes_every_step_in_order():
    executed = []

    class RecordingCursor:
        def execute(self, sql):
            executed.append(sql)

    cm.migrate(RecordingCursor())
    assert tuple(executed) == cm.CONSENT_SCHEMA_STEPS


class MetadataCursor:
    def __init__(
        self,
        *,
        missing_column=None,
        bad_column_spec=None,
        bad_fk=False,
        bad_check=None,
        missing_session_unique=False,
        bad_client_index=False,
        bad_session_status_check=False,
        session_status_definition=None,
    ):
        self.missing_column = missing_column
        self.bad_column_spec = bad_column_spec
        self.bad_fk = bad_fk
        self.bad_check = bad_check
        self.missing_session_unique = missing_session_unique
        self.bad_client_index = bad_client_index
        self.bad_session_status_check = bad_session_status_check
        self.session_status_definition = session_status_definition or (
            "([status]=N'completed' OR [status]=N'failed' OR [status]=N'canceled' "
            "OR [status]=N'analyzing' OR [status]=N'consented' OR [status]=N'created')"
        )
        self._row = None

    def execute(self, sql, *params):
        query = _normalized(sql)
        if "select col_length" in query:
            col = params[0]
            self._row = (None if col == self.missing_column else 16,)
        elif "from sys.columns" in query:
            col = params[0]
            spec = cm.EXPECTED_CONSENT_COLUMNS[col]
            self._row = ("varchar", not spec[1]) if col == self.bad_column_spec else spec
        elif "from sys.foreign_keys" in query:
            self._row = None if self.bad_fk else (0, 0)
        elif "from sys.check_constraints" in query and "dbo.session" in query:
            self._row = (
                (0, 1, self.session_status_definition)
                if self.bad_session_status_check
                else (0, 0, self.session_status_definition)
            )
        elif "from sys.check_constraints" in query:
            check_name = params[0]
            self._row = None if check_name == self.bad_check else (0, 0)
        elif "from sys.indexes i" in query and "session_id" in query:
            self._row = None if self.missing_session_unique else (2,)
        elif "from sys.indexes" in query and "ix_consent_client_user" in query:
            self._row = None if self.bad_client_index else (0, 0, 1)
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def fetchone(self):
        return self._row


def test_verify_accepts_valid_consent_schema():
    cm.verify(MetadataCursor(), SchemaError)


@pytest.mark.parametrize(
    "kwargs,match",
    [
        ({"missing_column": "policy_version"}, r"consent\.policy_version"),
        ({"missing_column": "ip_hash"}, r"consent\.ip_hash"),
        ({"bad_column_spec": "retention_term_days"}, r"consent\.retention_term_days"),
        ({"bad_fk": True}, "FK_consent_client"),
        ({"bad_check": "CK_consent_both_accepted"}, "CK_consent_both_accepted"),
        ({"bad_check": "CK_consent_policy_version"}, "CK_consent_policy_version"),
        ({"bad_check": "CK_consent_retention_keep"}, "CK_consent_retention_keep"),
        ({"missing_session_unique": True}, r"consent\(session_id\)"),
        ({"bad_client_index": True}, "IX_consent_client_user"),
        ({"bad_session_status_check": True}, "CK_session_status"),
        (
            {
                "session_status_definition": (
                    "([status]=N'completed' OR [status]=N'failed' OR [status]=N'cancelled' "
                    "OR [status]=N'analyzing' OR [status]=N'created')"
                )
            },
            "incluyendo consented",
        ),
    ],
)
def test_verify_rejects_invalid_consent_schema(kwargs, match):
    with pytest.raises(SchemaError, match=match):
        cm.verify(MetadataCursor(**kwargs), SchemaError)


def test_prepare_and_dockerfile_wire_consent_migration():
    prepare_src = (BACKEND_DIR / "scripts" / "prepare_azure_database.py").read_text(encoding="utf-8")
    assert "from consent_migration import migrate as migrate_consent, verify as verify_consent" in prepare_src
    assert "migrate_consent(cursor)" in prepare_src
    assert "verify_consent(cursor, SeedError)" in prepare_src

    dockerfile_path = BACKEND_DIR / "Dockerfile"
    if dockerfile_path.exists():
        dockerfile_src = dockerfile_path.read_text(encoding="utf-8")
        assert "consent_migration.py" in dockerfile_src
        assert "consent_store.py" in dockerfile_src
