"""Unit and HTTP contract tests for UK GDPR consent persistence and recording guards (GDPR-02/03/04)."""

from contextlib import contextmanager
from datetime import datetime, timezone
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import consent_store
import main
from interview_live.router import create_interview_live_router


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


SESSION_UUID = "00000000-0000-0000-0000-0000000000aa"
USER_UUID = "00000000-0000-0000-0000-0000000000bb"
CLIENT_UUID = "00000000-0000-0000-0000-0000000000cc"
SCENARIO_UUID = "00000000-0000-0000-0000-0000000000dd"


class ConsentCursor:
    def __init__(
        self,
        *,
        session_status="created",
        policy_row=("1.0", "full_recording", 30),
        existing_consent_row=None,
        update_rowcount=1,
    ):
        self.session_status = session_status
        self.policy_row = policy_row
        self.existing_consent_row = existing_consent_row
        self.update_rowcount = update_rowcount
        self.calls = []
        self.rowcount = 0
        self._row = None

    def execute(self, sql, *params):
        q = _normalized(sql)
        self.calls.append((q, params))
        self.rowcount = 0
        self._row = None

        if "from dbo.session with (updlock, holdlock)" in q:
            self._row = (SESSION_UUID, self.session_status, SESSION_UUID)
        elif "from dbo.retention_policy" in q:
            self._row = self.policy_row
        elif "from dbo.consent" in q:
            self._row = self.existing_consent_row
        elif q.startswith("insert into dbo.consent") or q.startswith("insert into dbo.audit_event"):
            self.rowcount = 1
        elif q.startswith("update dbo.session"):
            self.rowcount = self.update_rowcount
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def fetchone(self):
        return self._row


def _patch_store(monkeypatch, cursor):
    @contextmanager
    def fake_db(_conn_str):
        yield cursor

    profile = {"id": USER_UUID, "client_id": CLIENT_UUID, "role": "spokesperson"}
    monkeypatch.setattr(consent_store.store, "database", fake_db)
    monkeypatch.setattr(consent_store.store, "resolve_user", lambda *_a, **_k: profile)
    monkeypatch.setattr(
        consent_store.spokesperson_store,
        "owned_session",
        lambda *_a, **_k: (SESSION_UUID, SCENARIO_UUID, cursor.session_status, SESSION_UUID),
    )


@pytest.mark.parametrize(
    "accept_rec,ack_del,policy_ver",
    [
        (False, True, "1.0"),
        (True, False, "1.0"),
        (None, None, "1.0"),
        (True, True, ""),
        (True, True, "   "),
    ],
)
def test_record_consent_rejects_incomplete_payload_without_db_writes(accept_rec, ack_del, policy_ver):
    with pytest.raises(consent_store.ConsentProblem) as err:
        consent_store.record_consent(
            "fake-sql",
            {"sub": USER_UUID},
            SESSION_UUID,
            accept_recording=accept_rec,
            acknowledge_deletion=ack_del,
            policy_version=policy_ver,
        )
    assert err.value.status == 400
    assert err.value.title == "consent_incomplete"


def test_record_consent_persists_consent_audit_and_transitions_session(monkeypatch):
    cursor = ConsentCursor(session_status="created", policy_row=("2.1", "full_recording", 30))
    _patch_store(monkeypatch, cursor)

    result = consent_store.record_consent(
        "fake-sql",
        {"sub": USER_UUID},
        SESSION_UUID,
        accept_recording=True,
        acknowledge_deletion=True,
        policy_version="2.1",
        client_ip="203.0.113.10",
        user_agent="Mozilla/5.0 VoxReadyTest",
    )

    assert result["sessionId"] == SESSION_UUID
    assert result["status"] == "consented"
    assert result["policyVersion"] == "2.1"
    assert len(result["consentId"]) == 36

    consent_insert = next((sql, params) for sql, params in cursor.calls if sql.startswith("insert into dbo.consent"))
    # IP is SHA-256 hashed (64 hex chars), never raw IP.
    assert len(consent_insert[1][8]) == 64
    assert "203.0.113.10" not in str(consent_insert[1])
    assert consent_insert[1][4] == "2.1"
    assert consent_insert[1][5] == "full_recording"
    assert consent_insert[1][6] == 30

    assert any(sql.startswith("insert into dbo.audit_event") and "session_consent_granted" in sql for sql, _ in cursor.calls)
    assert any(sql.startswith("update dbo.session") and "status = n'consented'" in sql for sql, _ in cursor.calls)


def test_record_consent_returns_policy_version_changed_409_when_policy_outdated(monkeypatch):
    cursor = ConsentCursor(session_status="created", policy_row=("2.0", "metrics_only", None))
    _patch_store(monkeypatch, cursor)

    with pytest.raises(consent_store.ConsentProblem) as err:
        consent_store.record_consent(
            "fake-sql",
            {"sub": USER_UUID},
            SESSION_UUID,
            accept_recording=True,
            acknowledge_deletion=True,
            policy_version="1.0",
        )

    assert err.value.status == 409
    assert err.value.title == "policy_version_changed"
    assert not any(sql.startswith("insert ") or sql.startswith("update ") for sql, _ in cursor.calls)


def test_record_consent_is_idempotent_when_already_consented_with_same_policy(monkeypatch):
    ts = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc)
    cursor = ConsentCursor(
        session_status="consented",
        policy_row=("1.0", "full_recording", 30),
        existing_consent_row=("consent-uuid-existing", "1.0", ts),
    )
    _patch_store(monkeypatch, cursor)

    result = consent_store.record_consent(
        "fake-sql",
        {"sub": USER_UUID},
        SESSION_UUID,
        accept_recording=True,
        acknowledge_deletion=True,
        policy_version="1.0",
    )

    assert result["consentId"] == "consent-uuid-existing"
    assert result["status"] == "consented"
    assert result["policyVersion"] == "1.0"
    assert not any(sql.startswith("insert ") or sql.startswith("update ") for sql, _ in cursor.calls)


@pytest.mark.parametrize("bad_status", ["analyzing", "completed", "failed", "cancelled"])
def test_record_consent_rejects_non_created_sessions(monkeypatch, bad_status):
    cursor = ConsentCursor(session_status=bad_status)
    _patch_store(monkeypatch, cursor)

    with pytest.raises(consent_store.ConsentProblem) as err:
        consent_store.record_consent(
            "fake-sql",
            {"sub": USER_UUID},
            SESSION_UUID,
            accept_recording=True,
            acknowledge_deletion=True,
            policy_version="1.0",
        )
    assert err.value.status == 409
    assert err.value.title == "invalid_state"


def test_http_consent_problem_json_and_recording_url_guards(monkeypatch):
    app = main.app
    app.dependency_overrides[main.verify_token] = lambda: {"sub": USER_UUID}
    try:
        client = TestClient(app)

        # 1. Incomplete consent -> 400 RFC 7807 problem+json
        res_400 = client.post(
            f"/v1/sessions/{SESSION_UUID}/consent",
            json={"acceptRecording": False, "acknowledgeDeletion": True, "policyVersion": "1.0"},
        )
        assert res_400.status_code == 400
        assert res_400.headers["content-type"].startswith("application/problem+json")
        assert res_400.json()["title"] == "consent_incomplete"

        # 2. Policy version mismatch -> 409 with title=policy_version_changed (expected by TechConsentView)
        cursor_outdated = ConsentCursor(session_status="created", policy_row=("2.0", "full_recording", 30))
        _patch_store(monkeypatch, cursor_outdated)
        monkeypatch.setattr(main, "SQL_CONN_STR", "fake-sql")
        res_policy = client.post(
            f"/v1/sessions/{SESSION_UUID}/consent",
            json={"acceptRecording": True, "acknowledgeDeletion": True, "policyVersion": "1.0"},
        )
        assert res_policy.status_code == 409
        assert res_policy.headers["content-type"].startswith("application/problem+json")
        assert res_policy.json()["title"] == "policy_version_changed"

        # 3. Recording URL without consent (status='created') -> 409 consent_required
        monkeypatch.setattr(
            main.spokesperson_store,
            "require_session_access",
            lambda *_a, **_k: {
                "id": SESSION_UUID,
                "scenario_id": SCENARIO_UUID,
                "status": "created",
                "profile": {"id": USER_UUID, "client_id": CLIENT_UUID, "role": "spokesperson"},
            },
        )
        res_unconsented = client.post(f"/v1/sessions/{SESSION_UUID}/recording-url")
        assert res_unconsented.status_code == 409
        assert res_unconsented.json()["title"] == "consent_required"

        # 4. Recording URL with invalid contentType -> 400 invalid_content_type
        res_mime = client.post(
            f"/v1/sessions/{SESSION_UUID}/recording-url",
            json={"contentType": "application/octet-stream"},
        )
        assert res_mime.status_code == 400
        assert res_mime.json()["title"] == "invalid_content_type"

        # 5. Recording URL with status='consented' but missing dbo.consent row -> 409 consent_required
        monkeypatch.setattr(
            main.spokesperson_store,
            "require_session_access",
            lambda *_a, **_k: {
                "id": SESSION_UUID,
                "scenario_id": SCENARIO_UUID,
                "status": "consented",
                "profile": {"id": USER_UUID, "client_id": CLIENT_UUID, "role": "spokesperson"},
            },
        )
        cursor_no_consent = ConsentCursor(session_status="consented", existing_consent_row=None)
        _patch_store(monkeypatch, cursor_no_consent)
        res_missing_row = client.post(f"/v1/sessions/{SESSION_UUID}/recording-url")
        assert res_missing_row.status_code == 409
        assert res_missing_row.json()["title"] == "consent_required"

        # 6. Happy path: POST /consent sets Cache-Control: no-store and returns consentId
        cursor_ok = ConsentCursor(session_status="created", policy_row=("1.0", "full_recording", 30))
        _patch_store(monkeypatch, cursor_ok)
        res_ok = client.post(
            f"/v1/sessions/{SESSION_UUID}/consent",
            json={"acceptRecording": True, "acknowledgeDeletion": True, "policyVersion": "1.0"},
            headers={"User-Agent": "VoxReady-QA/1.0", "X-Forwarded-For": "198.51.100.7, 10.0.0.1"},
        )
        assert res_ok.status_code == 200
        assert res_ok.headers.get("cache-control") == "no-store"
        body_ok = res_ok.json()
        assert body_ok["status"] == "consented"
        assert body_ok["policyVersion"] == "1.0"
        assert len(body_ok["consentId"]) == 36

        # 7. Recording URL succeeds for consented session with consent row (both empty body and valid codec MIME)
        cursor_with_consent = ConsentCursor(
            session_status="consented",
            existing_consent_row=("consent-uuid-1",),
        )
        _patch_store(monkeypatch, cursor_with_consent)
        monkeypatch.setattr(main, "STORAGE_CONN_STR", "")
        monkeypatch.setattr(main, "_require_body_reference", lambda *_args: None)
        res_rec_empty = client.post(f"/v1/sessions/{SESSION_UUID}/recording-url")
        assert res_rec_empty.status_code == 200
        assert "uploadUrl" in res_rec_empty.json()

        res_rec_mime = client.post(
            f"/v1/sessions/{SESSION_UUID}/recording-url",
            json={"contentType": "video/webm;codecs=vp9,opus"},
        )
        assert res_rec_mime.status_code == 200
        assert res_rec_mime.json()["blobPath"] == f"recordings/{SESSION_UUID}.webm"

        # 8. Mock upload disabled when DEV_AUTH=False -> 404
        monkeypatch.setattr(main, "DEV_AUTH", False)
        res_mock = client.put(f"/v1/sessions/{SESSION_UUID}/mock-upload")
        assert res_mock.status_code == 404
    finally:
        app.dependency_overrides.pop(main.verify_token, None)


def test_finish_session_blocks_created_or_missing_consent_row(monkeypatch):
    monkeypatch.setattr(main, "SQL_CONN_STR", "fake-sql")
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_a, **_k: {
            "id": SESSION_UUID,
            "scenario_id": SCENARIO_UUID,
            "status": "created",
            "profile": {"id": USER_UUID, "client_id": CLIENT_UUID, "role": "spokesperson"},
        },
    )

    class FinishConn:
        def __init__(self, status_val, has_consent):
            self.status_val = status_val
            self.has_consent = has_consent
            self._row = None

        def cursor(self):
            return self

        def execute(self, sql, *_params):
            q = _normalized(sql)
            if "from session with (updlock,holdlock)" in q:
                self._row = (SESSION_UUID, self.status_val, "rubric-1")
            elif "from analysis_job" in q:
                self._row = None
            elif "from dbo.consent" in q:
                self._row = ("consent-1",) if self.has_consent else None
            else:
                self._row = None
            return self

        def fetchone(self):
            return self._row

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    app = main.app
    app.dependency_overrides[main.verify_token] = lambda: {"sub": USER_UUID}
    try:
        client = TestClient(app)

        # status = 'created' -> 409 consent_required
        monkeypatch.setattr(main.pyodbc, "connect", lambda *_a, **_k: FinishConn("created", False))
        res_created = client.post(
            f"/v1/sessions/{SESSION_UUID}/finish",
            json={"blobPath": f"recordings/{SESSION_UUID}.webm"},
        )
        assert res_created.status_code == 409
        assert res_created.json()["title"] == "consent_required"

        # status = 'consented' but no dbo.consent row -> 409 consent_required
        monkeypatch.setattr(main.pyodbc, "connect", lambda *_a, **_k: FinishConn("consented", False))
        res_no_row = client.post(
            f"/v1/sessions/{SESSION_UUID}/finish",
            json={"blobPath": f"recordings/{SESSION_UUID}.webm"},
        )
        assert res_no_row.status_code == 409
        assert res_no_row.json()["title"] == "consent_required"
    finally:
        app.dependency_overrides.pop(main.verify_token, None)


def test_interview_live_router_rejects_turns_before_consent():
    app = FastAPI()
    router = create_interview_live_router(
        sql_conn_str_getter=lambda: "Driver={SQL Server};Server=fake;",
        verify_token_dep=lambda: {"sub": USER_UUID},
        require_session_access_fn=lambda _cs, _u, sid, read_only=False: {
            "id": SESSION_UUID,
            "status": "created",
            "external_session_id": sid,
        },
    )
    app.include_router(router)
    client = TestClient(app)

    resp = client.post(
        f"/v1/interview-live/sessions/{SESSION_UUID}/turns",
        files={"audio": ("turn_1.webm", b"x" * 2048, "audio/webm")},
        data={
            "baseSequenceNo": "1",
            "turnIndex": "1",
            "turnKind": "base",
            "questionText": "¿Qué pasó?",
        },
    )
    assert resp.status_code == 409
    assert "consentimiento" in resp.json()["detail"].lower()
