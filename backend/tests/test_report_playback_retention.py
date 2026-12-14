"""Tests for UK GDPR retention enforcement on /report and /recording-url playback (GDPR-07)."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main
import retention_store

SESSION_UUID = "66666666-6666-6666-6666-666666666666"
CLIENT_UUID = "77777777-7777-7777-7777-777777777777"
USER_UUID = "88888888-8888-8888-8888-888888888888"


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


class EvalCursor:
    def __init__(self, *, session_row, consent_row=None, policy_row=None):
        self.session_row = session_row
        self.consent_row = consent_row
        self.policy_row = policy_row
        self._row = None

    def execute(self, sql, *_params):
        q = _normalized(sql)
        self._row = None
        if "from dbo.session s" in q:
            self._row = self.session_row
        elif "from dbo.consent" in q:
            self._row = self.consent_row
        elif "from dbo.retention_policy" in q:
            self._row = self.policy_row
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def fetchone(self):
        return self._row


def test_evaluate_recording_access_enforces_most_restrictive_minimization():
    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    ten_days_ago = now - timedelta(days=10)

    # 1. Current policy metrics_only blocks even if consent snapshot was full_recording
    res_metrics_current = retention_store.evaluate_recording_access(
        EvalCursor(
            session_row=(CLIENT_UUID, ten_days_ago, ten_days_ago, ten_days_ago),
            consent_row=("1.0", "full_recording", 30),
            policy_row=("2.0", "metrics_only", None),
        ),
        SESSION_UUID,
        now=now,
    )
    assert res_metrics_current["allowed"] is False
    assert res_metrics_current["reason"] == "metrics_only"
    assert res_metrics_current["expiresAt"] is None

    # 2. Consent snapshot metrics_only blocks even if client later switched to full_recording
    res_metrics_consent = retention_store.evaluate_recording_access(
        EvalCursor(
            session_row=(CLIENT_UUID, ten_days_ago, ten_days_ago, ten_days_ago),
            consent_row=("1.0", "metrics_only", None),
            policy_row=("2.0", "full_recording", 90),
        ),
        SESSION_UUID,
        now=now,
    )
    assert res_metrics_consent["allowed"] is False
    assert res_metrics_consent["reason"] == "metrics_only"

    # 3. Current policy shortened term_days (30 -> 7) expires a 10-day-old session immediately
    res_shortened = retention_store.evaluate_recording_access(
        EvalCursor(
            session_row=(CLIENT_UUID, ten_days_ago, ten_days_ago, ten_days_ago),
            consent_row=("1.0", "full_recording", 30),
            policy_row=("2.0", "full_recording", 7),
        ),
        SESSION_UUID,
        now=now,
    )
    assert res_shortened["allowed"] is False
    assert res_shortened["reason"] == "expired"
    assert res_shortened["effectivePolicy"]["termDays"] == 7

    # 4. Client raised term_days (7 -> 90) cannot extend beyond consented 7 days
    res_cannot_extend = retention_store.evaluate_recording_access(
        EvalCursor(
            session_row=(CLIENT_UUID, ten_days_ago, ten_days_ago, ten_days_ago),
            consent_row=("1.0", "full_recording", 7),
            policy_row=("2.0", "full_recording", 90),
        ),
        SESSION_UUID,
        now=now,
    )
    assert res_cannot_extend["allowed"] is False
    assert res_cannot_extend["reason"] == "expired"
    assert res_cannot_extend["effectivePolicy"]["termDays"] == 7

    # 5. Active window allows playback and computes expiresAt
    res_valid = retention_store.evaluate_recording_access(
        EvalCursor(
            session_row=(CLIENT_UUID, ten_days_ago, ten_days_ago, ten_days_ago),
            consent_row=("1.0", "full_recording", 30),
            policy_row=("1.0", "full_recording", 30),
        ),
        SESSION_UUID,
        now=now,
    )
    assert res_valid["allowed"] is True
    assert res_valid["reason"] == "available"
    assert res_valid["expiresAt"] == "2026-12-30T12:00:00Z"


def test_generate_playback_sas_url_never_falls_back_to_hardcoded_storage_url(monkeypatch):
    monkeypatch.setattr(main, "STORAGE_CONN_STR", "")
    url, reason = main._generate_playback_sas_url(SESSION_UUID)
    assert url is None
    assert reason == "storage_unconfigured"

    # Even when BlobServiceClient raises an unexpected error, return None (never hardcoded URL)
    broken_sdk = MagicMock()
    broken_sdk.from_connection_string.side_effect = RuntimeError("storage timeout")
    monkeypatch.setattr(main, "STORAGE_CONN_STR", "fake-storage")
    monkeypatch.setattr(main, "BlobServiceClient", broken_sdk)
    url_err, reason_err = main._generate_playback_sas_url(SESSION_UUID)
    assert url_err is None
    assert reason_err == "storage_unconfigured"


class FakeReportSqlConn:
    """Minimal pyodbc connection stub for GET /sessions/{id}/report SQL lookups."""

    def __init__(self, fusion_payload):
        self.fusion_payload = fusion_payload
        self._row = None

    def cursor(self):
        return self

    def execute(self, sql, *_params):
        q = _normalized(sql)
        self._row = None
        if "select s.status, sc.title, u.display_name" in q:
            self._row = ("completed", "Crisis Corporativa", "María Pérez", datetime(2026, 12, 14, 1, 30), datetime(2026, 12, 14, 1, 45))
        elif "from analysis_pipeline_result apr" in q:
            self._row = (json.dumps(self.fusion_payload),)
        return self

    def fetchone(self):
        return self._row

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def _patch_report_env(monkeypatch, retention_eval, *, blob_exists=True):
    monkeypatch.setattr(main, "SQL_CONN_STR", "fake-sql")
    monkeypatch.setattr(main, "STORAGE_CONN_STR", "fake-storage")
    monkeypatch.setattr(
        main.spokesperson_store,
        "require_session_access",
        lambda *_a, **_k: {
            "id": SESSION_UUID,
            "scenario_id": "scen-1",
            "status": "completed",
            "profile": {"id": USER_UUID, "client_id": CLIENT_UUID, "role": "spokesperson"},
        },
    )
    monkeypatch.setattr(
        main,
        "_evaluate_session_recording_retention",
        lambda _sid: retention_eval,
    )
    fusion_payload = {
        "sessionId": SESSION_UUID,
        "overallScore": 84,
        "narrative": {"strengths": ["Claridad"], "improvements": ["Ritmo"], "crossSignal": "OK"},
        "areaScores": [{"area": "voice", "value": 84}],
    }
    monkeypatch.setattr(main.pyodbc, "connect", lambda *_a, **_k: FakeReportSqlConn(fusion_payload))

    storage = MagicMock()
    storage.from_connection_string.return_value.account_name = "voxreadytest"
    storage.from_connection_string.return_value.credential.account_key = "test-key"
    blob_client = storage.from_connection_string.return_value.get_container_client.return_value.get_blob_client.return_value
    blob_client.exists.return_value = blob_exists
    monkeypatch.setattr(main, "BlobServiceClient", storage)
    monkeypatch.setattr(main, "generate_blob_sas", lambda **_: "sig=valid-sas")
    return storage


@pytest.mark.parametrize("blocked_reason", ["metrics_only", "expired"])
def test_report_and_recording_url_block_playback_when_retention_denies(monkeypatch, blocked_reason):
    eval_result = {
        "allowed": False,
        "reason": blocked_reason,
        "expiresAt": "2026-12-01T00:00:00Z" if blocked_reason == "expired" else None,
        "effectivePolicy": {
            "version": "2.0",
            "keep": "metrics_only" if blocked_reason == "metrics_only" else "full_recording",
            "termDays": None if blocked_reason == "metrics_only" else 7,
        },
    }
    storage = _patch_report_env(monkeypatch, eval_result, blob_exists=True)
    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": USER_UUID}
    try:
        client = TestClient(main.app)

        res_report = client.get(f"/v1/sessions/{SESSION_UUID}/report")
        assert res_report.status_code == 200
        assert res_report.headers.get("cache-control") == "no-store"
        body = res_report.json()
        assert body['spokespersonName'] == 'María Pérez'
        assert body['sessionStartedAt'] == '2026-12-14T01:30:00Z'
        assert body['sessionCompletedAt'] == '2026-12-14T01:45:00Z'
        assert body["recordingUrl"] is None
        assert body["recordingAvailable"] is False
        assert body["recordingUnavailableReason"] == blocked_reason
        assert body["retentionPolicy"] == eval_result["effectivePolicy"]
        storage.from_connection_string.assert_not_called()

        res_play = client.get(f"/v1/sessions/{SESSION_UUID}/recording-url")
        assert res_play.status_code == 410
        assert res_play.headers.get("cache-control") == "no-store"
        assert res_play.headers["content-type"].startswith("application/problem+json")
        problem = res_play.json()
        assert problem["title"] == "recording_unavailable"
        assert problem["reason"] == blocked_reason
        storage.from_connection_string.assert_not_called()
    finally:
        main.app.dependency_overrides.clear()


def test_report_and_recording_url_handle_deleted_blob_and_available_blob(monkeypatch):
    allowed_eval = {
        "allowed": True,
        "reason": "available",
        "expiresAt": "2026-12-30T12:00:00Z",
        "effectivePolicy": {"version": "1.0", "keep": "full_recording", "termDays": 30},
    }
    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": USER_UUID}
    try:
        client = TestClient(main.app)

        # 1. Missing blob -> /report returns deleted, /recording-url returns 410 deleted
        _patch_report_env(monkeypatch, allowed_eval, blob_exists=False)
        res_report_del = client.get(f"/v1/sessions/{SESSION_UUID}/report")
        assert res_report_del.status_code == 200
        del_body = res_report_del.json()
        assert del_body["recordingUrl"] is None
        assert del_body["recordingAvailable"] is False
        assert del_body["recordingUnavailableReason"] == "deleted"

        res_play_del = client.get(f"/v1/sessions/{SESSION_UUID}/recording-url")
        assert res_play_del.status_code == 410
        assert res_play_del.json()["reason"] == "deleted"

        # 2. Existing blob within retention window -> SAS URL returned
        _patch_report_env(monkeypatch, allowed_eval, blob_exists=True)
        res_report_ok = client.get(f"/v1/sessions/{SESSION_UUID}/report")
        assert res_report_ok.status_code == 200
        ok_body = res_report_ok.json()
        assert ok_body["recordingAvailable"] is True
        assert ok_body["recordingUnavailableReason"] is None
        assert ok_body["recordingExpiresAt"] == "2026-12-30T12:00:00Z"
        assert ok_body["recordingUrl"].endswith(f"/recordings/{SESSION_UUID}.webm?sig=valid-sas")

        res_play_ok = client.get(f"/v1/sessions/{SESSION_UUID}/recording-url")
        assert res_play_ok.status_code == 200
        assert res_play_ok.headers.get("cache-control") == "no-store"
        play_body = res_play_ok.json()
        assert play_body["recordingAvailable"] is True
        assert play_body["playbackUrl"] == play_body["playback_url"]
        assert play_body["playbackUrl"].endswith("?sig=valid-sas")
    finally:
        main.app.dependency_overrides.clear()


def test_uppercase_uuid_resolves_lowercase_recording_blob_in_azure_storage(monkeypatch):
    upper_uuid = "46662FBC-0E5F-46D9-8491-03EC47DAE33B"
    lower_uuid = upper_uuid.lower()
    allowed_eval = {
        "allowed": True,
        "reason": "available",
        "expiresAt": "2026-12-30T12:00:00Z",
        "effectivePolicy": {"version": "1.0", "keep": "full_recording", "termDays": 30},
    }
    _patch_report_env(monkeypatch, allowed_eval, blob_exists=True)

    # Emulate case-sensitive Azure Blob Storage where only the lowercase blob exists
    existing_blobs = {f"recordings/{lower_uuid}.webm"}
    storage = MagicMock()
    storage.from_connection_string.return_value.account_name = "voxreadytest"
    storage.from_connection_string.return_value.credential.account_key = "test-key"

    def fake_get_blob_client(name):
        blob = MagicMock()
        blob.exists.return_value = name in existing_blobs
        return blob

    storage.from_connection_string.return_value.get_container_client.return_value.get_blob_client.side_effect = fake_get_blob_client
    monkeypatch.setattr(main, "BlobServiceClient", storage)

    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": USER_UUID}
    try:
        client = TestClient(main.app)

        res_report = client.get(f"/v1/sessions/{upper_uuid}/report")
        assert res_report.status_code == 200
        body = res_report.json()
        assert body["recordingAvailable"] is True
        assert body["recordingUrl"].endswith(f"/recordings/{lower_uuid}.webm?sig=valid-sas")

        res_play = client.get(f"/v1/sessions/{upper_uuid}/recording-url")
        assert res_play.status_code == 200
        assert res_play.json()["playbackUrl"].endswith(f"/recordings/{lower_uuid}.webm?sig=valid-sas")
    finally:
        main.app.dependency_overrides.clear()
