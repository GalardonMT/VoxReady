"""API, consent guard, hybrid timeout, hardening, and UK GDPR cleanup tests for session body baseline."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import baseline_store
import http_hardening
import main
import retention_job


SESSION_UPPER = "A1B2C3D4-E5F6-47A8-B9C0-112233445566"
SESSION_LOWER = SESSION_UPPER.lower()
CLIENT_ID = "33333333-3333-4333-8333-333333333333"
USER_ID = "22222222-2222-4222-8222-222222222222"


def _make_access(status: str = "consented"):
    return {
        "id": SESSION_LOWER,
        "scenario_id": "11111111-1111-4111-8111-111111111111",
        "status": status,
        "external_session_id": SESSION_LOWER,
        "profile": {"id": USER_ID, "client_id": CLIENT_ID, "role": "spokesperson"},
    }


@pytest.fixture
def authed_client():
    app = main.app
    app.dependency_overrides[main.verify_token] = lambda: {"sub": USER_ID}
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(main.verify_token, None)


def test_baseline_upload_url_enforces_consent_mime_and_canonical_path(authed_client, monkeypatch):
    monkeypatch.setattr(main, "STORAGE_CONN_STR", "")
    monkeypatch.setattr(main, "SQL_CONN_STR", "")
    monkeypatch.setattr(main.consent_store, "require_recorded_consent", lambda *_a, **_k: None)

    # 1. Sin consentimiento (status=created) -> 409 consent_required
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_a, **_k: _make_access("created"),
    )
    res_unconsented = authed_client.post(f"/v1/sessions/{SESSION_UPPER}/baseline/upload-url")
    assert res_unconsented.status_code == 409
    assert res_unconsented.json()["title"] == "consent_required"

    # 2. MIME inválido -> 400
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_a, **_k: _make_access("consented"),
    )
    res_mime = authed_client.post(
        f"/v1/sessions/{SESSION_UPPER}/baseline/upload-url",
        json={"contentType": "image/png"},
    )
    assert res_mime.status_code == 400
    assert res_mime.json()["title"] == "invalid_content_type"

    # 3. Sesión consentida -> ruta canónica baselines/<uuid>.webm en minúsculas
    res_ok = authed_client.post(
        f"/v1/sessions/{SESSION_UPPER}/baseline/upload-url",
        json={"contentType": "video/webm;codecs=vp8,opus"},
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["blobPath"] == f"baselines/{SESSION_LOWER}.webm"
    assert body["maxSizeBytes"] == baseline_store.BASELINE_MAX_SIZE_BYTES


def test_baseline_analyze_sync_ready_hybrid_timeout_and_path_validation(authed_client, monkeypatch):
    monkeypatch.setattr(main, "SQL_CONN_STR", "")
    monkeypatch.setattr(main.consent_store, "require_recorded_consent", lambda *_a, **_k: None)
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_a, **_k: _make_access("consented"),
    )

    # 1. Rechaza blobPath de otra sesión (aislamiento)
    res_bad_path = authed_client.post(
        f"/v1/sessions/{SESSION_UPPER}/baseline/analyze",
        json={"blobPath": "baselines/other-session.webm"},
    )
    assert res_bad_path.status_code == 422

    # 2. Respuesta rápida del worker (modo síncrono -> HTTP 200 ready)
    upserts: list[dict] = []
    real_upsert = baseline_store.upsert_session_baseline

    def _spy_upsert(*args, **kwargs):
        res = real_upsert(*args, **kwargs)
        upserts.append(res)
        return res

    monkeypatch.setattr(main.baseline_store, "upsert_session_baseline", _spy_upsert)

    async def _fake_worker_ready(_payload, *, wait_timeout_seconds=18.0):
        return {
            "outcome": "completed",
            "data": {
                "status": "ready",
                "qualityStatus": "partial",
                "durationSeconds": 25.4,
                "framesAnalyzed": 25,
                "visibleZones": ["head", "shoulders", "torso"],
                "excludedZones": ["hands"],
                "baselineMetrics": {"head_pitch_median_deg": 3.2},
                "message": "Tu referencia corporal está registrada.",
            },
        }

    monkeypatch.setattr(main, "trigger_worker_baseline_analysis", _fake_worker_ready)
    res_ready = authed_client.post(
        f"/v1/sessions/{SESSION_UPPER}/baseline/analyze",
        json={"blobPath": f"baselines/{SESSION_LOWER}.webm", "durationSeconds": 26.0},
    )
    assert res_ready.status_code == 200
    body_ready = res_ready.json()
    assert body_ready["status"] == "ready"
    assert body_ready["qualityStatus"] == "partial"
    assert body_ready["visibleZones"] == ["head", "shoulders", "torso"]
    assert body_ready["excludedZones"] == ["hands"]
    assert body_ready["fallbackToAsync"] is False
    assert [u["status"] for u in upserts] == ["pending", "ready"]

    # 3. Cold start / timeout del worker (modo híbrido Opción A -> HTTP 202 pending)
    async def _fake_worker_timeout(_payload, *, wait_timeout_seconds=18.0):
        return {"outcome": "timeout", "error": "timeout"}

    monkeypatch.setattr(main, "trigger_worker_baseline_analysis", _fake_worker_timeout)
    res_async = authed_client.post(
        f"/v1/sessions/{SESSION_UPPER}/baseline/analyze",
        json={"waitTimeoutSeconds": 15.0},
    )
    assert res_async.status_code == 202
    body_async = res_async.json()
    assert body_async["status"] == "pending"
    assert body_async["fallbackToAsync"] is True
    assert body_async["canContinueWithoutBaseline"] is True

    # 4. Worker retorna calidad insuficiente -> HTTP 200 failed con canRetry=True
    async def _fake_worker_poor(_payload, *, wait_timeout_seconds=18.0):
        return {
            "outcome": "completed",
            "data": {
                "status": "failed",
                "qualityStatus": "poor",
                "framesAnalyzed": 20,
                "visibleZones": [],
                "excludedZones": ["head", "shoulders", "torso", "hands"],
                "errorMessage": "No se detectaron hombros ni rostro con suficiente claridad.",
            },
        }

    monkeypatch.setattr(main, "trigger_worker_baseline_analysis", _fake_worker_poor)
    res_poor = authed_client.post(f"/v1/sessions/{SESSION_UPPER}/baseline/analyze", json={})
    assert res_poor.status_code == 200
    body_poor = res_poor.json()
    assert body_poor["status"] == "failed"
    assert body_poor["canRetry"] is True
    assert body_poor["canContinueWithoutBaseline"] is True


def test_baseline_skip_and_get_endpoints(authed_client, monkeypatch):
    monkeypatch.setattr(main, "SQL_CONN_STR", "")
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_a, **_k: _make_access("consented"),
    )

    res_skip = authed_client.post(f"/v1/sessions/{SESSION_UPPER}/baseline/skip")
    assert res_skip.status_code == 200
    assert res_skip.json()["status"] == "skipped"

    res_get = authed_client.get(f"/v1/sessions/{SESSION_UPPER}/baseline")
    assert res_get.status_code == 200
    assert res_get.json()["status"] == "none"
    assert res_get.json()["sessionId"] == SESSION_LOWER


def test_baseline_analyze_forwards_user_excluded_zones_and_skips_when_all_excluded(authed_client, monkeypatch):
    monkeypatch.setattr(main, "SQL_CONN_STR", "")
    monkeypatch.setattr(main.consent_store, "require_recorded_consent", lambda *_a, **_k: None)
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_a, **_k: _make_access("consented"),
    )

    captured = []

    async def _fake_worker(payload, *, wait_timeout_seconds=18.0):
        captured.append(payload)
        return {
            "outcome": "completed",
            "data": {
                "status": "ready",
                "qualityStatus": "good",
                "framesAnalyzed": 24,
                "visibleZones": ["head", "shoulders", "torso", "hands"],
                "excludedZones": ["hands"],
                "baselineMetrics": {"userExcludedZones": ["hands"]},
            },
        }

    monkeypatch.setattr(main, "trigger_worker_baseline_analysis", _fake_worker)

    res = authed_client.post(
        f"/v1/sessions/{SESSION_UPPER}/baseline/analyze",
        json={"excludedZones": ["HANDS", "unknown_zone", "hands"]},
    )
    assert res.status_code == 200
    assert captured[-1].excludedZones == ["hands"]
    body = res.json()
    assert body["visibleZones"] == ["head", "shoulders", "torso"]
    assert body["excludedZones"] == ["hands"]

    # Excluir las 4 zonas omite calibración sin invocar al worker
    before_calls = len(captured)
    res_all = authed_client.post(
        f"/v1/sessions/{SESSION_UPPER}/baseline/analyze",
        json={"excludedZones": ["head", "shoulders", "torso", "hands"]},
    )
    assert res_all.status_code == 200
    assert res_all.json()["status"] == "skipped"
    assert len(captured) == before_calls


def test_http_hardening_classifies_baseline_analyze_as_ai_bucket():
    assert http_hardening._AI_PATH_RE.match(f"/v1/sessions/{SESSION_LOWER}/baseline/analyze")
    assert http_hardening._AI_PATH_RE.match(f"/sessions/{SESSION_LOWER}/baseline/analyze")
    assert http_hardening._MEDIA_UPLOAD_PATH_RE.match(f"/v1/sessions/{SESSION_LOWER}/baseline/mock-upload")


def test_retention_job_purges_orphan_baseline_blobs_only_after_grace_window():
    now = datetime(2026, 12, 14, 20, 0, 0, tzinfo=timezone.utc)
    deleted_paths: list[str] = []

    class _FakeBlobClient:
        def __init__(self, name: str):
            self._name = name

        def delete_blob(self, version_id=None):
            deleted_paths.append(self._name)

    class _FakeContainer:
        def list_blobs(self, name_starts_with: str = ""):
            assert name_starts_with == "baselines/"
            return [
                SimpleNamespace(name=f"baselines/{SESSION_LOWER}.webm", last_modified=now - timedelta(minutes=90)),
                SimpleNamespace(name="baselines/recent-active.webm", last_modified=now - timedelta(minutes=10)),
                SimpleNamespace(name="recordings/should-never-touch.webm", last_modified=now - timedelta(days=10)),
            ]

        def get_blob_client(self, blob_path: str):
            return _FakeBlobClient(blob_path)

    class _FakeBlobService:
        def get_container_client(self, _name: str):
            return _FakeContainer()

    class _FakeCursor:
        def __init__(self):
            self._rows = []

        def execute(self, sql: str, *params):
            q = " ".join(sql.split()).lower()
            if "sp_getapplock" in q:
                self._rows = [(0,)]
            else:
                self._rows = []

        def fetchone(self):
            return self._rows[0] if self._rows else None

        def fetchall(self):
            return list(self._rows)

    class _FakeConn:
        def cursor(self):
            return _FakeCursor()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    summary = retention_job.run_retention_sweep(
        sql_connection_string="ignored",
        storage_connection_string="ignored",
        dry_run=False,
        now=now,
        connection_factory=lambda: _FakeConn(),
        blob_service_client=_FakeBlobService(),
    )
    assert summary["baselineBlobsScanned"] == 2
    assert summary["baselineBlobsEligible"] == 1
    assert summary["baselineBlobsPurged"] == 1
    assert deleted_paths == [f"baselines/{SESSION_LOWER}.webm"]
