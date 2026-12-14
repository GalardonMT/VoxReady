"""Tests and AST guardrails for global RFC 4122 lowercase UUID canonicalization."""

from __future__ import annotations

import ast
from pathlib import Path
import sys
import uuid

from fastapi.testclient import TestClient
import pyodbc
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main
import retention_job
import sql_ids


UPPER_UUID = "46662FBC-0E5F-46D9-8491-03EC47DAE33B"
LOWER_UUID = UPPER_UUID.lower()


def test_guid_output_converter_decodes_sql_server_bytes_le_to_lowercase():
    parsed = uuid.UUID(LOWER_UUID)
    assert sql_ids.guid_output_converter(parsed.bytes_le) == LOWER_UUID
    assert sql_ids.guid_output_converter(bytearray(parsed.bytes_le)) == LOWER_UUID
    assert sql_ids.guid_output_converter(memoryview(parsed.bytes_le)) == LOWER_UUID
    assert sql_ids.guid_output_converter(UPPER_UUID.encode("ascii")) == LOWER_UUID
    assert sql_ids.guid_output_converter(f"{{{UPPER_UUID}}}") == LOWER_UUID
    assert sql_ids.guid_output_converter(None) is None


def test_canonical_uuid_and_canonical_identifier():
    assert sql_ids.canonical_uuid(UPPER_UUID) == LOWER_UUID
    assert sql_ids.canonical_uuid(f"  {{{UPPER_UUID}}}  ") == LOWER_UUID
    assert sql_ids.canonical_uuid(uuid.UUID(LOWER_UUID)) == LOWER_UUID
    with pytest.raises(ValueError):
        sql_ids.canonical_uuid("not-a-uuid")
    with pytest.raises(ValueError):
        sql_ids.canonical_uuid(True)

    assert sql_ids.canonical_identifier(UPPER_UUID) == LOWER_UUID
    assert sql_ids.canonical_identifier("session-crisis-001") == "session-crisis-001"
    assert sql_ids.canonical_identifier("  session-UPPER-Alias  ") == "session-UPPER-Alias"
    assert sql_ids.canonical_optional_identifier(None) is None
    assert sql_ids.canonical_optional_identifier("   ") is None
    assert sql_ids.canonical_optional_identifier(UPPER_UUID) == LOWER_UUID


def test_connect_sql_registers_guid_output_converter(monkeypatch):
    registered = []

    class FakeConn:
        def add_output_converter(self, sqltype, func):
            registered.append((sqltype, func))

    captured = {}

    def fake_connect(conn_str, *, timeout=30, autocommit=False):
        captured["conn_str"] = conn_str
        captured["timeout"] = timeout
        captured["autocommit"] = autocommit
        return FakeConn()

    monkeypatch.setattr(pyodbc, "connect", fake_connect)
    sql_ids.connect_sql("Server=tcp:example.database.windows.net,1433;Database=sqldb;", timeout=12, autocommit=True)

    assert captured["conn_str"].startswith("DRIVER={ODBC Driver 18 for SQL Server};")
    assert captured["timeout"] == 12
    assert captured["autocommit"] is True
    assert registered == [(pyodbc.SQL_GUID, sql_ids.guid_output_converter)]


def test_ast_guardrail_forbids_direct_pyodbc_connect_outside_sql_ids():
    """No production backend module may call pyodbc.connect directly outside sql_ids.py."""
    violations: list[str] = []
    for py_file in sorted(BACKEND_DIR.rglob("*.py")):
        rel = py_file.relative_to(BACKEND_DIR)
        if rel.parts[0] == "tests" or rel.name == "sql_ids.py":
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(rel))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if (
                    node.func.attr == "connect"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "pyodbc"
                ):
                    violations.append(f"{rel.as_posix()}:{node.lineno}")
    assert violations == [], f"Direct pyodbc.connect() calls forbidden; use sql_ids.connect_sql(): {violations}"


def test_blob_path_builders_emit_single_canonical_lowercase_path():
    playback_paths = main._candidate_playback_blob_names(
        UPPER_UUID,
        external_session_id=UPPER_UUID,
    )
    assert playback_paths == [f"recordings/{LOWER_UUID}.webm"]

    retention_paths = retention_job._candidate_session_blob_paths(
        internal_session_id=UPPER_UUID,
        external_session_id=UPPER_UUID,
        recording_blob_path=None,
    )
    assert retention_paths == [f"recordings/{LOWER_UUID}.webm"]

    # Non-UUID legacy external alias is still supported alongside canonical internal UUID.
    legacy_paths = retention_job._candidate_session_blob_paths(
        internal_session_id=UPPER_UUID,
        external_session_id="session-legacy-001",
        recording_blob_path=None,
    )
    assert legacy_paths == [
        "recordings/session-legacy-001.webm",
        f"recordings/{LOWER_UUID}.webm",
    ]


def test_http_boundary_normalizes_uppercase_session_id_to_lowercase(monkeypatch):
    seen_ids: list[str] = []
    seen_body_ids: list[str] = []

    def fake_access(_cs, _user, session_id, *, read_only=False):
        seen_ids.append(session_id)
        return {
            "id": LOWER_UUID,
            "scenario_id": "11111111-1111-4111-8111-111111111111",
            "status": "consented",
            "external_session_id": LOWER_UUID,
            "profile": {"id": "22222222-2222-4222-8222-222222222222", "client_id": "33333333-3333-4333-8333-333333333333", "role": "spokesperson"},
        }

    monkeypatch.setattr(main.spokesperson_store, "require_session_access", fake_access)
    monkeypatch.setattr(main.consent_store, "require_recorded_consent", lambda *_a, **_k: None)
    # This fixture represents a legacy session: keep the body gate in the
    # request path, but do not open a real SQL connection in this UUID test.
    monkeypatch.setattr(main, "_require_body_reference", lambda _cs, session_id: seen_body_ids.append(session_id))
    monkeypatch.setattr(main, "STORAGE_CONN_STR", "")

    app = main.app
    app.dependency_overrides[main.verify_token] = lambda: {"sub": "22222222-2222-4222-8222-222222222222"}
    try:
        client = TestClient(app)
        res = client.post(f"/v1/sessions/{UPPER_UUID}/recording-url")
        assert res.status_code == 200
        body = res.json()
        assert body["blobPath"] == f"recordings/{LOWER_UUID}.webm"
        assert seen_ids == [LOWER_UUID]
        assert seen_body_ids == [LOWER_UUID]
    finally:
        app.dependency_overrides.pop(main.verify_token, None)
