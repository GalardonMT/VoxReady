"""Tests for idempotent UK GDPR video retention purge job, CLI, and Master API (GDPR-09 / GDPR-10)."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main
import retention_job

CLIENT_A = "11111111-1111-1111-1111-111111111111"
MASTER_ID = "22222222-2222-2222-2222-222222222222"
USER_ID = "33333333-3333-3333-3333-333333333333"
SESS_METRICS = "44444444-4444-4444-4444-444444444441"
SESS_EXPIRED = "44444444-4444-4444-4444-444444444442"
SESS_ACTIVE_WINDOW = "44444444-4444-4444-4444-444444444443"
SESS_IN_FLIGHT = "44444444-4444-4444-4444-444444444444"
CASE_REVIEWED = "55555555-5555-5555-5555-555555555551"
CASE_PENDING_RECENT = "55555555-5555-5555-5555-555555555552"
CASE_PENDING_OVERDUE = "55555555-5555-5555-5555-555555555553"


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


class FakeResourceNotFoundError(Exception):
    status_code = 404


FakeResourceNotFoundError.__name__ = "ResourceNotFoundError"


class FakeBlobService:
    """In-memory Blob Storage stub tracking deleted blobs and rejecting unsafe deletions."""

    def __init__(self, initial_blobs=None):
        # map: (container, blob_name) -> set of version_ids (None means base blob)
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
                            raise FakeResourceNotFoundError(f"Missing {blob_name}")
                        versions.remove(version_id)
                        if not versions:
                            service.blobs.pop(key, None)

                return _Blob()

        return _Container()


class FakeRetentionJobConn:
    """In-memory SQL connection supporting sp_getapplock, sessions, consents, policies, labeling cases, and audit."""

    def __init__(
        self,
        *,
        sessions=None,
        consents=None,
        policies=None,
        labeling_cases=None,
        lock_result=0,
    ):
        self.sessions = {s["id"]: dict(s) for s in (sessions or [])}
        self.consents = dict(consents or {})
        self.policies = dict(policies or {})
        self.labeling_cases = {c["id"]: dict(c) for c in (labeling_cases or [])}
        self.audit_events = []
        self.lock_result = lock_result
        self.commits = 0
        self.rollbacks = 0
        self.closed = False
        self.lock_released = False
        self.sql_log = []

    def cursor(self):
        return FakeRetentionJobCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class FakeRetentionJobCursor:
    def __init__(self, conn: FakeRetentionJobConn):
        self.conn = conn
        self._rows = []
        self._row = None

    def execute(self, sql, *params):
        q = _normalized(sql)
        self.conn.sql_log.append(q)
        self._rows = []
        self._row = None

        if "sys.sp_getapplock" in q:
            self._row = (self.conn.lock_result,)
        elif "sys.sp_releaseapplock" in q:
            self.conn.lock_released = True
        elif "from dbo.session s" in q and "media_purged_at is null" in q:
            client_filter = str(params[0]) if params else None
            rows = []
            for s in self.conn.sessions.values():
                if s.get("is_deleted", False) or s.get("media_purged_at") is not None:
                    continue
                if str(s["status"]).lower() not in ("completed", "failed", "cancelled"):
                    continue
                if client_filter and s["client_id"] != client_filter:
                    continue
                rows.append(
                    (
                        s["id"],
                        s["client_id"],
                        s.get("external_session_id"),
                        s["status"],
                        s.get("recording_blob_path"),
                    )
                )
            self._rows = rows
        elif q.startswith("select s.client_id, s.finished_at, s.recording_uploaded_at, s.created_at from dbo.session s"):
            sid = str(params[0])
            s = self.conn.sessions.get(sid)
            if s and not s.get("is_deleted", False):
                self._row = (
                    s["client_id"],
                    s.get("finished_at"),
                    s.get("recording_uploaded_at"),
                    s.get("created_at"),
                )
        elif "from dbo.consent" in q:
            sid = str(params[0])
            self._row = self.conn.consents.get(sid)
        elif "from dbo.retention_policy" in q:
            cid = str(params[0])
            self._row = self.conn.policies.get(cid)
        elif q.startswith("update dbo.session set media_purged_at"):
            reason, sid = params
            s = self.conn.sessions[str(sid)]
            if s.get("media_purged_at") is None:
                s["media_purged_at"] = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)
                s["media_purge_reason"] = str(reason)
        elif q.startswith("select object_id(n'dbo.labeling_case'"):
            self._row = (999,)
        elif "from dbo.labeling_case lc" in q:
            client_filter = str(params[0]) if params else None
            rows = []
            for c in self.conn.labeling_cases.values():
                if c.get("evidence_purged_at") is not None:
                    continue
                if not str(c.get("recording_evidence_path") or "").startswith("labeling-evidence/"):
                    continue
                sess = self.conn.sessions.get(c["session_id"])
                if not sess or str(sess["status"]).lower() not in ("completed", "failed", "cancelled"):
                    continue
                if client_filter and c["client_id"] != client_filter:
                    continue
                rows.append(
                    (
                        c["id"],
                        c["client_id"],
                        c["session_id"],
                        c["status"],
                        c["recording_evidence_path"],
                        c.get("recording_version_id"),
                        c["created_at"],
                        c.get("resolved_at"),
                    )
                )
            self._rows = rows
        elif q.startswith("update dbo.labeling_case set evidence_purged_at"):
            case_id = str(params[0])
            c = self.conn.labeling_cases[case_id]
            if c.get("evidence_purged_at") is None:
                c["evidence_purged_at"] = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)
        elif q.startswith("insert into dbo.audit_event"):
            self.conn.audit_events.append(
                {
                    "client_id": params[0],
                    "actor_user_id": params[1],
                    "event_type": params[2],
                    "entity_type": params[3],
                    "entity_id": params[4],
                    "detail": json.loads(params[5]),
                }
            )
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


def _build_fixture_env(now):
    sessions = [
        # Completed session whose consent was metrics_only -> immediately eligible
        {
            "id": SESS_METRICS,
            "client_id": CLIENT_A,
            "external_session_id": f"ext-{SESS_METRICS}",
            "status": "completed",
            "recording_blob_path": f"recordings/ext-{SESS_METRICS}.webm",
            "finished_at": now - timedelta(hours=2),
            "created_at": now - timedelta(hours=3),
            "media_purged_at": None,
        },
        # Completed session 45 days old under 30d full_recording -> expired & eligible
        {
            "id": SESS_EXPIRED,
            "client_id": CLIENT_A,
            "external_session_id": SESS_EXPIRED,
            "status": "completed",
            "recording_blob_path": f"recordings/{SESS_EXPIRED}.webm",
            "finished_at": now - timedelta(days=45),
            "created_at": now - timedelta(days=45),
            "media_purged_at": None,
        },
        # Completed session 5 days old under 30d full_recording -> must NOT be purged
        {
            "id": SESS_ACTIVE_WINDOW,
            "client_id": CLIENT_A,
            "external_session_id": SESS_ACTIVE_WINDOW,
            "status": "completed",
            "recording_blob_path": f"recordings/{SESS_ACTIVE_WINDOW}.webm",
            "finished_at": now - timedelta(days=5),
            "created_at": now - timedelta(days=5),
            "media_purged_at": None,
        },
        # In-flight analyzing session -> must NEVER be purged
        {
            "id": SESS_IN_FLIGHT,
            "client_id": CLIENT_A,
            "external_session_id": SESS_IN_FLIGHT,
            "status": "analyzing",
            "recording_blob_path": f"recordings/{SESS_IN_FLIGHT}.webm",
            "finished_at": None,
            "created_at": now - timedelta(days=60),
            "media_purged_at": None,
        },
    ]
    consents = {
        SESS_METRICS: ("2.0", "metrics_only", None),
        SESS_EXPIRED: ("1.0", "full_recording", 30),
        SESS_ACTIVE_WINDOW: ("1.0", "full_recording", 30),
        SESS_IN_FLIGHT: ("2.0", "metrics_only", None),
    }
    policies = {
        CLIENT_A: ("1.0", "full_recording", 30),
    }
    labeling_cases = [
        # Reviewed case for expired session -> purge evidence
        {
            "id": CASE_REVIEWED,
            "client_id": CLIENT_A,
            "session_id": SESS_EXPIRED,
            "status": "reviewed",
            "recording_evidence_path": f"labeling-evidence/{SESS_EXPIRED}/job-1/abc.webm",
            "recording_version_id": "v-sealed-1",
            "created_at": now - timedelta(days=45),
            "resolved_at": now - timedelta(days=40),
            "evidence_purged_at": None,
        },
        # Recent pending case for metrics_only session -> PRESERVE for QA review!
        {
            "id": CASE_PENDING_RECENT,
            "client_id": CLIENT_A,
            "session_id": SESS_METRICS,
            "status": "pending",
            "recording_evidence_path": f"labeling-evidence/{SESS_METRICS}/job-2/def.webm",
            "recording_version_id": None,
            "created_at": now - timedelta(days=2),
            "resolved_at": None,
            "evidence_purged_at": None,
        },
        # Overdue pending case (120 days > 90 max) for expired session -> purge evidence
        {
            "id": CASE_PENDING_OVERDUE,
            "client_id": CLIENT_A,
            "session_id": SESS_EXPIRED,
            "status": "pending",
            "recording_evidence_path": f"labeling-evidence/{SESS_EXPIRED}/job-3/ghi.webm",
            "recording_version_id": None,
            "created_at": now - timedelta(days=120),
            "resolved_at": None,
            "evidence_purged_at": None,
        },
    ]
    blobs = [
        ("recordings", f"recordings/ext-{SESS_METRICS}.webm", None),
        ("recordings", f"recordings/{SESS_EXPIRED}.webm", None),
        ("recordings", f"recordings/{SESS_ACTIVE_WINDOW}.webm", None),
        ("recordings", f"recordings/{SESS_IN_FLIGHT}.webm", None),
        ("recordings", f"labeling-evidence/{SESS_EXPIRED}/job-1/abc.webm", None),
        ("recordings", f"labeling-evidence/{SESS_EXPIRED}/job-1/abc.webm", "v-sealed-1"),
        ("recordings", f"labeling-evidence/{SESS_METRICS}/job-2/def.webm", None),
        ("recordings", f"labeling-evidence/{SESS_EXPIRED}/job-3/ghi.webm", None),
        # Microlesson training video MUST NEVER BE TOUCHED
        ("recordings", "microlessons/course-video-1.mp4", None),
    ]
    return sessions, consents, policies, labeling_cases, blobs


def test_dry_run_reports_candidates_without_mutating_sql_or_blobs():
    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    sessions, consents, policies, cases, blobs = _build_fixture_env(now)
    conn = FakeRetentionJobConn(
        sessions=sessions, consents=consents, policies=policies, labeling_cases=cases
    )
    storage = FakeBlobService(blobs)

    res = retention_job.run_retention_sweep(
        sql_connection_string="fake",
        dry_run=True,
        now=now,
        connection_factory=lambda: conn,
        blob_service_client=storage,
    )

    assert res["status"] == "completed"
    assert res["dryRun"] is True
    assert res["sessionsScanned"] == 3  # excludes in-flight analyzing session
    assert res["sessionsEligible"] == 2  # metrics_only + expired
    assert res["sessionsPurged"] == 0
    assert res["blobsDeleted"] == 0
    assert res["labelingEvidenceEligible"] == 2  # reviewed + overdue pending
    assert res["labelingEvidencePurged"] == 0
    assert res["labelingPendingPreserved"] == 1  # recent pending QA case protected
    assert storage.deleted_calls == []
    assert conn.audit_events == []
    assert conn.commits == 0
    assert conn.lock_released is True


def test_real_purge_deletes_only_eligible_videos_and_is_idempotent_on_retry():
    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    sessions, consents, policies, cases, blobs = _build_fixture_env(now)
    conn = FakeRetentionJobConn(
        sessions=sessions, consents=consents, policies=policies, labeling_cases=cases
    )
    storage = FakeBlobService(blobs)

    # First real run
    res1 = retention_job.run_retention_sweep(
        sql_connection_string="fake",
        dry_run=False,
        now=now,
        connection_factory=lambda: conn,
        blob_service_client=storage,
    )

    assert res1["status"] == "completed"
    assert res1["sessionsPurged"] == 2
    assert res1["labelingEvidencePurged"] == 2
    assert res1["labelingPendingPreserved"] == 1
    assert res1["errors"] == []

    # Verify purged sessions marked with exact reason
    assert conn.sessions[SESS_METRICS]["media_purge_reason"] == "metrics_only"
    assert conn.sessions[SESS_EXPIRED]["media_purge_reason"] == "expired"
    assert conn.sessions[SESS_ACTIVE_WINDOW]["media_purged_at"] is None
    assert conn.sessions[SESS_IN_FLIGHT]["media_purged_at"] is None

    # Verify protected blobs are still intact
    assert ("recordings", f"recordings/{SESS_ACTIVE_WINDOW}.webm") in storage.blobs
    assert ("recordings", f"recordings/{SESS_IN_FLIGHT}.webm") in storage.blobs
    assert ("recordings", f"labeling-evidence/{SESS_METRICS}/job-2/def.webm") in storage.blobs
    assert ("recordings", "microlessons/course-video-1.mp4") in storage.blobs

    # Verify purged blobs (including sealed version_id) are gone
    assert ("recordings", f"recordings/ext-{SESS_METRICS}.webm") not in storage.blobs
    assert ("recordings", f"recordings/{SESS_EXPIRED}.webm") not in storage.blobs
    assert ("recordings", f"labeling-evidence/{SESS_EXPIRED}/job-1/abc.webm") not in storage.blobs
    assert ("recordings", f"labeling-evidence/{SESS_EXPIRED}/job-3/ghi.webm") not in storage.blobs

    # Verify zero transcript or report mutations (Option B: video-only purge!)
    assert not any("session_turn" in sql or "analysis_pipeline_result" in sql or "dbo.report" in sql for sql in conn.sql_log)

    # Verify audit events written (2 media + 2 evidence + 1 summary)
    event_types = [e["event_type"] for e in conn.audit_events]
    assert event_types.count("retention_media_purged") == 2
    assert event_types.count("retention_evidence_purged") == 2
    assert event_types.count("retention_job_completed") == 1

    # Second run is 100% idempotent (0 new purges, 0 deletes)
    storage.deleted_calls.clear()
    res2 = retention_job.run_retention_sweep(
        sql_connection_string="fake",
        dry_run=False,
        now=now,
        connection_factory=lambda: conn,
        blob_service_client=storage,
    )
    assert res2["sessionsPurged"] == 0
    assert res2["labelingEvidencePurged"] == 0
    assert res2["labelingPendingPreserved"] == 1
    assert storage.deleted_calls == []


def test_applock_contention_skips_sweep_cleanly():
    conn = FakeRetentionJobConn(lock_result=-1)
    storage = FakeBlobService([])
    res = retention_job.run_retention_sweep(
        sql_connection_string="fake",
        dry_run=False,
        connection_factory=lambda: conn,
        blob_service_client=storage,
    )
    assert res["status"] == "skipped_locked"
    assert res["sessionsScanned"] == 0
    assert storage.deleted_calls == []


@pytest.mark.parametrize(
    "bad_path,prefix",
    [
        ("microlessons/course.mp4", "recordings/"),
        ("microlessons/course.mp4", "labeling-evidence/"),
        ("recordings/../microlessons/course.mp4", "recordings/"),
        ("reports/session_report.json", "recordings/"),
        ("recordings/", "recordings/"),
        ("", "recordings/"),
    ],
)
def test_safe_blob_path_blocks_microlessons_reports_and_traversal(bad_path, prefix):
    assert retention_job._is_safe_blob_path(bad_path, required_prefix=prefix) is False


def test_master_retention_run_and_runs_endpoints_enforce_rbac(monkeypatch):
    @contextmanager
    def fake_db(_conn_str):
        class _Cur:
            def execute(self, sql, *_params):
                q = _normalized(sql)
                self._rows = []
                self._row = None
                if "from dbo.client" in q:
                    self._row = (CLIENT_A, "Acme")
                elif "from dbo.audit_event" in q:
                    self._rows = [
                        (
                            "ae-1",
                            CLIENT_A,
                            MASTER_ID,
                            "retention_job_completed",
                            "retention_job",
                            None,
                            json.dumps({"sessionsPurged": 1, "blobsDeleted": 1}),
                            datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc),
                            "Master",
                            "master@voxready.invalid",
                        )
                    ]
                return self

            def fetchone(self):
                return self._row

            def fetchall(self):
                return self._rows

        yield _Cur()

    role_state = {"role": "spokesperson"}

    def fake_resolve(_cur, _claims, *, master=False, **_kwargs):
        if master and role_state["role"] != "master_config":
            from fastapi import HTTPException

            raise HTTPException(403, "Solo master_config.")
        return {"id": MASTER_ID, "client_id": None, "role": role_state["role"]}

    monkeypatch.setattr(main, "SQL_CONN_STR", "fake-sql")
    monkeypatch.setattr(main.master_store, "database", fake_db)
    monkeypatch.setattr(main.master_store, "resolve_user", fake_resolve)
    monkeypatch.setattr(
        main.retention_job,
        "run_retention_sweep",
        lambda **kwargs: {
            "status": "completed",
            "dryRun": kwargs["dry_run"],
            "clientId": kwargs["client_id"],
            "sessionsScanned": 2,
            "sessionsEligible": 1,
            "sessionsPurged": 0,
            "blobsDeleted": 0,
            "blobsAlreadyMissing": 0,
            "labelingCasesScanned": 0,
            "labelingEvidenceEligible": 0,
            "labelingEvidencePurged": 0,
            "labelingPendingPreserved": 0,
            "errors": [],
            "items": [],
            "labelingItems": [],
        },
    )
    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": MASTER_ID}
    try:
        client = TestClient(main.app)

        # spokesperson & client_admin forbidden
        for forbidden_role in ("spokesperson", "client_admin"):
            role_state["role"] = forbidden_role
            assert client.post("/v1/api/master/retention/run", json={"dryRun": True}).status_code == 403
            assert client.get("/v1/api/master/retention/runs").status_code == 403

        # master_config succeeds with Cache-Control: no-store
        role_state["role"] = "master_config"
        res_run = client.post(
            "/v1/api/master/retention/run",
            json={"dryRun": True, "clientId": CLIENT_A, "batchSize": 25},
        )
        assert res_run.status_code == 200
        assert res_run.headers.get("cache-control") == "no-store"
        assert res_run.json()["dryRun"] is True
        assert res_run.json()["clientId"] == CLIENT_A

        res_runs = client.get(f"/v1/api/master/retention/runs?clientId={CLIENT_A}")
        assert res_runs.status_code == 200
        assert res_runs.headers.get("cache-control") == "no-store"
        assert res_runs.json()["total"] == 1
        assert res_runs.json()["items"][0]["eventType"] == "retention_job_completed"
    finally:
        main.app.dependency_overrides.clear()
