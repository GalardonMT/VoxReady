"""Unit and HTTP tests for UK GDPR deletion requests and erasure execution (GDPR-12 / QA-11 / QA-15)."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import re
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import deletion_store
import main

CLIENT_A = "11111111-1111-1111-1111-111111111111"
USER_A = "22222222-2222-2222-2222-222222222221"
USER_B = "22222222-2222-2222-2222-222222222222"
MASTER_ID = "33333333-3333-3333-3333-333333333333"
SESS_1 = "44444444-4444-4444-4444-444444444441"
SESS_2 = "44444444-4444-4444-4444-444444444442"
SESS_OTHER = "44444444-4444-4444-4444-444444444449"
CASE_1 = "55555555-5555-5555-5555-555555555551"


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


class FakeResourceNotFoundError(Exception):
    status_code = 404


FakeResourceNotFoundError.__name__ = "ResourceNotFoundError"


class FakeBlobService:
    def __init__(self, initial_blobs=None):
        self.blobs = {}
        for container, name, version_id in (initial_blobs or []):
            self.blobs.setdefault((container, name), set()).add(version_id)
        self.deleted_calls = []

    def get_container_client(self, container_name):
        service = self

        class _Container:
            def get_blob_client(self, blob_name):
                class _Blob:
                    def delete_blob(self, version_id=None):
                        service.deleted_calls.append((container_name, blob_name, version_id))
                        key = (container_name, blob_name)
                        versions = service.blobs.get(key)
                        if not versions or version_id not in versions:
                            raise FakeResourceNotFoundError(blob_name)
                        versions.remove(version_id)
                        if not versions:
                            service.blobs.pop(key, None)

                return _Blob()

        return _Container()


class FakeDeletionCursor:
    """In-memory SQL cursor emulating deletion_request, sessions, transcripts, consents, users, and audit."""

    def __init__(self):
        self.clients = {CLIENT_A: "Empresa Demo"}
        self.users = {
            USER_A: {
                "id": USER_A,
                "client_id": CLIENT_A,
                "email": "vocero.a@empresa.invalid",
                "display_name": "Vocero A",
                "role": "spokesperson",
                "is_deleted": False,
                "password": "x",
                "password_hash": "y",
            },
            USER_B: {
                "id": USER_B,
                "client_id": CLIENT_A,
                "email": "vocero.b@empresa.invalid",
                "display_name": "Vocero B",
                "role": "spokesperson",
                "is_deleted": False,
                "password": None,
                "password_hash": None,
            },
            MASTER_ID: {
                "id": MASTER_ID,
                "client_id": None,
                "email": "master@voxready.invalid",
                "display_name": "Master Config",
                "role": "master_config",
                "is_deleted": False,
                "password": None,
                "password_hash": None,
            },
        }
        self.sessions = {
            SESS_1: {
                "id": SESS_1,
                "user_id": USER_A,
                "client_id": CLIENT_A,
                "external_session_id": f"ext-{SESS_1}",
                "recording_blob_path": f"recordings/ext-{SESS_1}.webm",
                "scenario_title": "Crisis de Producto",
                "is_deleted": False,
                "media_purged_at": None,
                "media_purge_reason": None,
            },
            SESS_2: {
                "id": SESS_2,
                "user_id": USER_A,
                "client_id": CLIENT_A,
                "external_session_id": SESS_2,
                "recording_blob_path": f"recordings/{SESS_2}.webm",
                "scenario_title": "Incidente Operativo",
                "is_deleted": False,
                "media_purged_at": None,
                "media_purge_reason": None,
            },
            SESS_OTHER: {
                "id": SESS_OTHER,
                "user_id": USER_B,
                "client_id": CLIENT_A,
                "external_session_id": SESS_OTHER,
                "recording_blob_path": f"recordings/{SESS_OTHER}.webm",
                "scenario_title": "Otro Vocero",
                "is_deleted": False,
                "media_purged_at": None,
                "media_purge_reason": None,
            },
        }
        self.labeling_cases = {
            CASE_1: {
                "id": CASE_1,
                "session_id": SESS_1,
                "status": "pending",
                "recording_evidence_path": f"labeling-evidence/{SESS_1}/job-1/sha.webm",
                "recording_version_id": "ver-1",
                "evidence_purged_at": None,
            }
        }
        self.requests = {}
        self.audit_events = []
        self.cleared_turns = []
        self.cleared_questions = []
        self.cleared_pipeline_results = []
        self.cleared_reports = []
        self.scrubbed_consents = []
        self.reset_progress_users = []
        self.cancelled_schedule_users = []
        self.revoked_pending_emails = []
        self._rows = []
        self._row = None

    def execute(self, sql, *params):
        q = _normalized(sql)
        self._rows = []
        self._row = None

        if "from dbo.deletion_request with (updlock, holdlock)" in q and "subject_user_id = ?" in q:
            uid = str(params[0])
            self._rows = [
                (r["id"], r["scope"], r["session_id"])
                for r in self.requests.values()
                if r["subject_user_id"] == uid and r["status"] == "pending"
            ]
        elif "from dbo.deletion_request with (updlock, holdlock)" in q and "where id = ?" in q:
            rid = str(params[0])
            r = self.requests.get(rid)
            if r:
                self._row = (r["id"], r["client_id"], r["subject_user_id"], r["session_id"], r["scope"], r["status"])
        elif q.startswith("insert into dbo.deletion_request"):
            rid, cid, uid, sid, scope, reason = params
            now = datetime(2026, 12, 10, 13, len(self.requests), tzinfo=timezone.utc)
            self.requests[str(rid)] = {
                "id": str(rid),
                "client_id": str(cid),
                "subject_user_id": str(uid),
                "session_id": str(sid) if sid else None,
                "scope": str(scope),
                "reason": reason,
                "status": "pending",
                "requested_at": now,
                "processed_at": None,
                "processed_by": None,
                "resolution_note": None,
                "execution_summary_json": None,
            }
        elif q.startswith("select dr.id, dr.scope, dr.session_id"):
            if "where dr.id = ?" in q:
                r = self.requests.get(str(params[0]))
                if r:
                    self._row = self._my_tuple(r)
            else:
                uid, cid = str(params[0]), str(params[1])
                matching = [
                    r for r in self.requests.values()
                    if r["subject_user_id"] == uid and r["client_id"] == cid
                ]
                matching.sort(key=lambda x: x["requested_at"], reverse=True)
                self._rows = [self._my_tuple(r) for r in matching]
        elif "from dbo.deletion_request dr join dbo.client c" in q:
            if "where dr.id = ?" in q:
                r = self.requests.get(str(params[0]))
                if r:
                    self._row = self._master_tuple(r)
            else:
                matching = list(self.requests.values())
                idx = 0
                if "and dr.status = ?" in q:
                    st = str(params[idx])
                    idx += 1
                    matching = [r for r in matching if r["status"] == st]
                if "and dr.client_id = ?" in q:
                    cid = str(params[idx])
                    matching = [r for r in matching if r["client_id"] == cid]
                matching.sort(key=lambda x: (0 if x["status"] == "pending" else 1, -x["requested_at"].timestamp()))
                self._rows = [self._master_tuple(r) for r in matching]
        elif q.startswith("select id, external_session_id, recording_blob_path from dbo.session"):
            if "where id = ?" in q:
                sid, uid, cid = str(params[0]), str(params[1]), str(params[2])
                s = self.sessions.get(sid)
                if s and s["user_id"] == uid and s["client_id"] == cid and not s["is_deleted"]:
                    self._rows = [(s["id"], s["external_session_id"], s["recording_blob_path"])]
            else:
                uid, cid = str(params[0]), str(params[1])
                self._rows = [
                    (s["id"], s["external_session_id"], s["recording_blob_path"])
                    for s in self.sessions.values()
                    if s["user_id"] == uid and s["client_id"] == cid and not s["is_deleted"]
                ]
        elif q.startswith("select object_id(n'dbo.labeling_case'"):
            self._row = (100,)
        elif q.startswith("select object_id(n'dbo.body_baseline'"):
            self._row = (102,)
        elif q.startswith("select object_id(n'dbo.pending_access'"):
            self._row = (101,)
        elif q.startswith("select id, recording_evidence_path, recording_version_id from dbo.labeling_case"):
            sid = str(params[0])
            self._rows = [
                (c["id"], c["recording_evidence_path"], c["recording_version_id"])
                for c in self.labeling_cases.values()
                if c["session_id"] == sid and c["recording_evidence_path"].startswith("labeling-evidence/")
            ]
        elif q.startswith("update dbo.labeling_case set evidence_purged_at"):
            self.labeling_cases[str(params[0])]["evidence_purged_at"] = datetime.now(timezone.utc)
        elif q.startswith("update dbo.session set is_deleted = 1"):
            s = self.sessions[str(params[0])]
            s["is_deleted"] = True
            s["media_purged_at"] = datetime.now(timezone.utc)
            s["media_purge_reason"] = "deletion_request"
        elif q.startswith("update dbo.session_turn"):
            self.cleared_turns.append(str(params[0]))
        elif q.startswith("update dbo.session_question"):
            self.cleared_questions.append(str(params[0]))
        elif q.startswith("update apr set summary_json = null"):
            self.cleared_pipeline_results.append(str(params[0]))
        elif q.startswith("update dbo.report set is_current = 0"):
            self.cleared_reports.append(str(params[0]))
        elif q.startswith("update dbo.consent set ip_hash = null"):
            self.scrubbed_consents.append(str(params[0]))
        elif q.startswith("update dbo.user_area_progress"):
            self.reset_progress_users.append(str(params[0]))
        elif q.startswith("select email from dbo.app_user where id = ?"):
            u = self.users.get(str(params[0]))
            self._row = (u["email"],) if u else None
        elif q.startswith("update dbo.schedule set status = n'cancelled'"):
            self.cancelled_schedule_users.append(str(params[0]))
        elif q.startswith("update dbo.pending_access"):
            self.revoked_pending_emails.append(str(params[1]))
        elif q.startswith("update dbo.app_user set email = ?"):
            new_email, new_name, uid = params
            u = self.users[str(uid)]
            u["email"] = str(new_email)
            u["display_name"] = str(new_name)
            u["password"] = None
            u["password_hash"] = None
            u["is_deleted"] = True
        elif q.startswith("update dbo.deletion_request set status = n'rejected'"):
            actor_id, note, rid = params
            r = self.requests[str(rid)]
            r["status"] = "rejected"
            r["processed_by"] = str(actor_id)
            r["processed_at"] = datetime.now(timezone.utc)
            r["resolution_note"] = note
        elif q.startswith("update dbo.deletion_request set status = n'completed'"):
            actor_id, note, summary_json, rid = params
            r = self.requests[str(rid)]
            r["status"] = "completed"
            r["processed_by"] = str(actor_id)
            r["processed_at"] = datetime.now(timezone.utc)
            r["resolution_note"] = note
            r["execution_summary_json"] = summary_json
        elif q.startswith("insert into dbo.audit_event"):
            self.audit_events.append(
                {
                    "client_id": params[0],
                    "actor_user_id": params[1],
                    "event_type": params[2],
                    "entity_id": params[3],
                    "detail": json.loads(params[4]),
                }
            )
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def _my_tuple(self, r):
        s = self.sessions.get(r["session_id"]) if r["session_id"] else None
        return (
            r["id"],
            r["scope"],
            r["session_id"],
            s["external_session_id"] if s else None,
            s["scenario_title"] if s else None,
            r["reason"],
            r["status"],
            r["requested_at"],
            r["processed_at"],
            r["resolution_note"],
            r["execution_summary_json"],
        )

    def _master_tuple(self, r):
        u = self.users[r["subject_user_id"]]
        proc = self.users.get(r["processed_by"]) if r["processed_by"] else None
        s = self.sessions.get(r["session_id"]) if r["session_id"] else None
        return (
            r["id"],
            r["client_id"],
            self.clients[r["client_id"]],
            r["subject_user_id"],
            u["display_name"],
            u["email"],
            r["scope"],
            r["session_id"],
            s["external_session_id"] if s else None,
            s["scenario_title"] if s else None,
            r["reason"],
            r["status"],
            r["requested_at"],
            r["processed_at"],
            r["processed_by"],
            proc["display_name"] if proc else None,
            r["resolution_note"],
            r["execution_summary_json"],
        )

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


def _patch_owned_session(monkeypatch, cursor: FakeDeletionCursor):
    def fake_owned(_cur, profile, sid):
        for s in cursor.sessions.values():
            if (s["id"] == sid or s["external_session_id"] == sid) and s["user_id"] == profile["id"] and s["client_id"] == profile["client_id"] and not s["is_deleted"]:
                return (s["id"], "scen-1", "completed", s["external_session_id"])
        raise HTTPException(404, "Sesión no encontrada.")

    monkeypatch.setattr(deletion_store.spokesperson_store, "owned_session", fake_owned)


def test_spokesperson_creates_lists_and_blocks_duplicates_and_foreign_sessions(monkeypatch):
    cursor = FakeDeletionCursor()
    _patch_owned_session(monkeypatch, cursor)
    profile_a = {"id": USER_A, "client_id": CLIENT_A, "role": "spokesperson"}

    # Foreign session rejected with 404
    with pytest.raises(HTTPException) as err_foreign:
        deletion_store.create_deletion_request(cursor, profile_a, scope="single_session", session_id=SESS_OTHER)
    assert err_foreign.value.status_code == 404

    # Valid single_session request succeeds
    created = deletion_store.create_deletion_request(
        cursor, profile_a, scope="single_session", session_id=f"ext-{SESS_1}", reason="No deseo conservarla"
    )
    assert created["status"] == "pending"
    assert created["scope"] == "single_session"
    assert created["sessionId"] == SESS_1

    # Duplicate pending single_session fails with 409
    with pytest.raises(deletion_store.DeletionProblem) as err_dup:
        deletion_store.create_deletion_request(cursor, profile_a, scope="single_session", session_id=SESS_1)
    assert err_dup.value.status == 409
    assert err_dup.value.title == "deletion_request_duplicate"

    # Full account request allowed when only single_session is pending, then blocks further requests
    req_full = deletion_store.create_deletion_request(cursor, profile_a, scope="full_account", reason="Derecho al olvido")
    assert req_full["scope"] == "full_account"

    with pytest.raises(deletion_store.DeletionProblem) as err_covered:
        deletion_store.create_deletion_request(cursor, profile_a, scope="single_session", session_id=SESS_2)
    assert err_covered.value.status == 409

    listed = deletion_store.list_my_deletion_requests(cursor, profile_a)
    assert len(listed) == 2


def test_approve_single_session_erases_blobs_including_pending_labeling_and_scrubs_sql(monkeypatch):
    cursor = FakeDeletionCursor()
    _patch_owned_session(monkeypatch, cursor)
    storage = FakeBlobService(
        [
            ("recordings", f"recordings/ext-{SESS_1}.webm", None),
            ("recordings", f"labeling-evidence/{SESS_1}/job-1/sha.webm", None),
            ("recordings", f"labeling-evidence/{SESS_1}/job-1/sha.webm", "ver-1"),
            ("recordings", f"recordings/{SESS_2}.webm", None),
            ("recordings", "microlessons/training-1.mp4", None),
            ("reports", f"ext-{SESS_1}_report.json", None),
            ("reports", f"{SESS_2}_report.json", None),
        ]
    )
    profile_a = {"id": USER_A, "client_id": CLIENT_A, "role": "spokesperson"}
    master = {"id": MASTER_ID, "client_id": None, "role": "master_config"}

    req = deletion_store.create_deletion_request(cursor, profile_a, scope="single_session", session_id=SESS_1)
    result = deletion_store.process_deletion_request(
        cursor,
        req["id"],
        actor_profile=master,
        decision="approve",
        resolution_note="Ejecutado conforme Art. 17 UK GDPR",
        blob_service_client=storage,
    )

    assert result["status"] == "completed"
    assert result["executionSummary"] == {
        "accountAnonymized": False,
        "labelingEvidencePurged": 1,
        "recordingBlobsDeleted": 1,
        "reportBlobsDeleted": 1,
        "sessionsErased": 1,
    }

    # SESS_1 erased completely (including pending labeling evidence!)
    assert cursor.sessions[SESS_1]["is_deleted"] is True
    assert cursor.sessions[SESS_1]["media_purge_reason"] == "deletion_request"
    assert cursor.labeling_cases[CASE_1]["evidence_purged_at"] is not None
    assert SESS_1 in cursor.cleared_turns
    assert SESS_1 in cursor.cleared_questions
    assert SESS_1 in cursor.cleared_pipeline_results
    assert SESS_1 in cursor.cleared_reports
    assert SESS_1 in cursor.scrubbed_consents
    assert ("recordings", f"recordings/ext-{SESS_1}.webm") not in storage.blobs
    assert ("recordings", f"labeling-evidence/{SESS_1}/job-1/sha.webm") not in storage.blobs
    assert ("reports", f"ext-{SESS_1}_report.json") not in storage.blobs

    # SESS_2, user account, and microlessons remain completely untouched
    assert cursor.sessions[SESS_2]["is_deleted"] is False
    assert cursor.users[USER_A]["is_deleted"] is False
    assert ("recordings", f"recordings/{SESS_2}.webm") in storage.blobs
    assert ("recordings", "microlessons/training-1.mp4") in storage.blobs
    assert ("reports", f"{SESS_2}_report.json") in storage.blobs

    # Re-processing same request fails with 409
    with pytest.raises(deletion_store.DeletionProblem) as err_again:
        deletion_store.process_deletion_request(
            cursor, req["id"], actor_profile=master, decision="approve", blob_service_client=storage
        )
    assert err_again.value.status == 409
    assert err_again.value.title == "deletion_request_already_processed"


def test_approve_full_account_erases_all_sessions_and_anonymizes_user(monkeypatch):
    cursor = FakeDeletionCursor()
    _patch_owned_session(monkeypatch, cursor)
    purged_body_accounts = []
    monkeypatch.setattr(deletion_store.body_calibration_store, "purge_account_data",
                        lambda _cursor, **scope: purged_body_accounts.append(scope))
    storage = FakeBlobService(
        [
            ("recordings", f"recordings/ext-{SESS_1}.webm", None),
            ("recordings", f"recordings/{SESS_2}.webm", None),
            ("recordings", f"recordings/{SESS_OTHER}.webm", None),
            ("recordings", f"labeling-evidence/{SESS_1}/job-1/sha.webm", None),
            ("reports", f"ext-{SESS_1}_report.json", None),
            ("reports", f"{SESS_2}_report.json", None),
        ]
    )
    profile_a = {"id": USER_A, "client_id": CLIENT_A, "role": "spokesperson"}
    master = {"id": MASTER_ID, "client_id": None, "role": "master_config"}

    req = deletion_store.create_deletion_request(cursor, profile_a, scope="full_account")
    result = deletion_store.process_deletion_request(
        cursor,
        req["id"],
        actor_profile=master,
        decision="approve",
        blob_service_client=storage,
    )

    assert result["status"] == "completed"
    assert result["executionSummary"]["sessionsErased"] == 2
    assert result["executionSummary"]["accountAnonymized"] is True
    assert purged_body_accounts == [{"user_id": USER_A, "client_id": CLIENT_A}]
    assert cursor.sessions[SESS_1]["is_deleted"] is True
    assert cursor.sessions[SESS_2]["is_deleted"] is True
    assert cursor.sessions[SESS_OTHER]["is_deleted"] is False
    assert USER_A in cursor.reset_progress_users
    assert USER_A in cursor.cancelled_schedule_users
    assert "vocero.a@empresa.invalid" in cursor.revoked_pending_emails
    assert cursor.users[USER_A]["is_deleted"] is True
    assert cursor.users[USER_A]["display_name"] == "Usuario eliminado"
    assert cursor.users[USER_A]["email"] == f"deleted-{USER_A}@erased.invalid"
    assert ("recordings", f"recordings/{SESS_OTHER}.webm") in storage.blobs


def test_reject_requires_note_and_preserves_user_data(monkeypatch):
    cursor = FakeDeletionCursor()
    _patch_owned_session(monkeypatch, cursor)
    profile_a = {"id": USER_A, "client_id": CLIENT_A, "role": "spokesperson"}
    master = {"id": MASTER_ID, "client_id": None, "role": "master_config"}

    req = deletion_store.create_deletion_request(cursor, profile_a, scope="all_recordings")

    with pytest.raises(deletion_store.DeletionProblem) as err_short:
        deletion_store.process_deletion_request(cursor, req["id"], actor_profile=master, decision="reject", resolution_note="no")
    assert err_short.value.status == 400
    assert err_short.value.title == "resolution_note_required"

    rejected = deletion_store.process_deletion_request(
        cursor, req["id"], actor_profile=master, decision="reject", resolution_note="Solicitud retirada por el usuario."
    )
    assert rejected["status"] == "rejected"
    assert rejected["resolutionNote"] == "Solicitud retirada por el usuario."
    assert cursor.sessions[SESS_1]["is_deleted"] is False
    assert cursor.users[USER_A]["is_deleted"] is False

    # User can submit a fresh request after rejection
    req2 = deletion_store.create_deletion_request(cursor, profile_a, scope="all_recordings")
    assert req2["status"] == "pending"


def test_http_endpoints_enforce_rbac_and_cache_control(monkeypatch):
    cursor = FakeDeletionCursor()
    _patch_owned_session(monkeypatch, cursor)
    role_state = {"role": "spokesperson", "id": USER_A, "client_id": CLIENT_A}

    @contextmanager
    def fake_db(_conn_str):
        yield cursor

    def fake_resolve(_cur, _claims, *, master=False, **_kwargs):
        if master and role_state["role"] != "master_config":
            raise HTTPException(403, "Solo master_config.")
        return dict(role_state)

    monkeypatch.setattr(main, "SQL_CONN_STR", "fake-sql")
    monkeypatch.setattr(main.master_store, "database", fake_db)
    monkeypatch.setattr(main.master_store, "resolve_user", fake_resolve)
    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": USER_A}
    try:
        client = TestClient(main.app)

        # Spokesperson creates & lists own requests, cannot open master queue
        res_create = client.post(
            "/v1/me/deletion-requests",
            json={"scope": "all_recordings", "reason": "Test GDPR"},
        )
        assert res_create.status_code == 201
        assert res_create.headers.get("cache-control") == "no-store"
        req_id = res_create.json()["id"]

        res_mine = client.get("/v1/me/deletion-requests")
        assert res_mine.status_code == 200
        assert res_mine.headers.get("cache-control") == "no-store"
        assert res_mine.json()["total"] == 1

        assert client.get("/v1/api/master/deletion-requests").status_code == 403
        assert (
            client.post(
                f"/v1/api/master/deletion-requests/{req_id}/process",
                json={"decision": "reject", "resolutionNote": "Intento no autorizado"},
            ).status_code
            == 403
        )

        # client_admin cannot create spokesperson requests nor access master queue
        role_state.update({"role": "client_admin", "id": USER_B, "client_id": CLIENT_A})
        assert client.post("/v1/me/deletion-requests", json={"scope": "all_recordings"}).status_code == 403
        assert client.get("/v1/api/master/deletion-requests").status_code == 403

        # master_config lists and rejects with problem+json validation
        role_state.update({"role": "master_config", "id": MASTER_ID, "client_id": None})
        res_queue = client.get("/v1/api/master/deletion-requests?status=pending")
        assert res_queue.status_code == 200
        assert res_queue.headers.get("cache-control") == "no-store"
        assert res_queue.json()["total"] == 1

        res_bad_reject = client.post(
            f"/v1/api/master/deletion-requests/{req_id}/process",
            json={"decision": "reject", "resolutionNote": "ok"},
        )
        assert res_bad_reject.status_code == 400
        assert res_bad_reject.headers["content-type"].startswith("application/problem+json")
        assert res_bad_reject.headers.get("cache-control") == "no-store"

        res_reject = client.post(
            f"/v1/api/master/deletion-requests/{req_id}/process",
            json={"decision": "reject", "resolutionNote": "Cancelada a petición del titular."},
        )
        assert res_reject.status_code == 200
        assert res_reject.json()["status"] == "rejected"
    finally:
        main.app.dependency_overrides.clear()
