"""Unit and HTTP tests for versioned retention policy store and Master API (GDPR-06)."""

from contextlib import contextmanager
from datetime import datetime, timezone
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import consent_store
import main
import retention_store

CLIENT_UUID = "11111111-1111-1111-1111-111111111111"
OTHER_CLIENT_UUID = "22222222-2222-2222-2222-222222222222"
MASTER_UUID = "33333333-3333-3333-3333-333333333333"
USER_UUID = "44444444-4444-4444-4444-444444444444"
SESSION_UUID = "55555555-5555-5555-5555-555555555555"


def _normalized(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip().lower()


class FakeRetentionDbCursor:
    """In-memory fake cursor emulating dbo.client, dbo.retention_policy, dbo.audit_event."""

    def __init__(self, *, clients=None, policies=None, actor_role="master_config"):
        self.clients = dict(clients if clients is not None else {CLIENT_UUID: "Acme Corp"})
        # Each policy dict: id, client_id, keep, term_days, version_label, is_current, effective_from, created_by
        self.policies = list(policies or [])
        self.audit_events = []
        self.actor_role = actor_role
        self._rows = []
        self._row = None

    def execute(self, sql, *params):
        q = _normalized(sql)
        self._rows = []
        self._row = None

        if q.startswith("select id, name from dbo.client"):
            cid = str(params[0])
            if cid in self.clients:
                self._row = (cid, self.clients[cid])
        elif "from dbo.retention_policy rp" in q and "left join dbo.app_user" in q:
            cid = str(params[0])
            matching = [p for p in self.policies if p["client_id"] == cid]
            matching.sort(
                key=lambda p: (p["is_current"], p["effective_from"]),
                reverse=True,
            )
            self._rows = [
                (
                    p["id"],
                    p["version_label"],
                    p["keep"],
                    p["term_days"],
                    p["is_current"],
                    p["effective_from"],
                    p["created_by"],
                    "Master Config",
                    "master@voxready.invalid",
                )
                for p in matching
            ]
        elif "from dbo.retention_policy with (updlock, holdlock)" in q:
            cid = str(params[0])
            matching = [p for p in self.policies if p["client_id"] == cid]
            matching.sort(key=lambda p: p["effective_from"], reverse=True)
            self._rows = [
                (p["id"], p["version_label"], p["keep"], p["term_days"], p["is_current"])
                for p in matching
            ]
        elif q.startswith("select top 1 version_label, keep, term_days from dbo.retention_policy"):
            cid = str(params[0])
            current = [p for p in self.policies if p["client_id"] == cid and p["is_current"]]
            current.sort(key=lambda p: p["effective_from"], reverse=True)
            if current:
                top = current[0]
                self._row = (top["version_label"], top["keep"], top["term_days"])
        elif q.startswith("update dbo.retention_policy set is_current = 0"):
            cid = str(params[0])
            for p in self.policies:
                if p["client_id"] == cid and p["is_current"]:
                    p["is_current"] = False
        elif q.startswith("insert into dbo.retention_policy"):
            policy_id, cid, keep, term_days, version_label, created_by = params
            self.policies.append(
                {
                    "id": str(policy_id),
                    "client_id": str(cid),
                    "keep": str(keep),
                    "term_days": int(term_days) if term_days is not None else None,
                    "version_label": str(version_label),
                    "is_current": True,
                    "effective_from": datetime(2026, 12, 9, 22, len(self.policies), tzinfo=timezone.utc),
                    "created_by": str(created_by),
                }
            )
        elif q.startswith("insert into dbo.audit_event"):
            self.audit_events.append(params)
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


def _patch_master_api(monkeypatch, cursor, role="master_config"):
    @contextmanager
    def fake_db(_conn_str):
        yield cursor

    def fake_resolve(_cursor, _claims, *, master=False, **_kwargs):
        if master and role != "master_config":
            from fastapi import HTTPException

            raise HTTPException(403, "Se requiere el rol master_config.")
        return {
            "id": MASTER_UUID if role == "master_config" else USER_UUID,
            "client_id": None if role == "master_config" else CLIENT_UUID,
            "role": role,
        }

    monkeypatch.setattr(main, "SQL_CONN_STR", "fake-sql")
    monkeypatch.setattr(main.master_store, "database", fake_db)
    monkeypatch.setattr(main.master_store, "resolve_user", fake_resolve)


def test_get_default_and_versioned_updates_with_idempotency_and_audit(monkeypatch):
    cursor = FakeRetentionDbCursor()
    _patch_master_api(monkeypatch, cursor, role="master_config")
    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": MASTER_UUID}
    try:
        client = TestClient(main.app)

        # 1. Default policy when client has no rows yet
        res_get = client.get(f"/v1/api/master/clients/{CLIENT_UUID}/retention-policy")
        assert res_get.status_code == 200
        assert res_get.headers.get("cache-control") == "no-store"
        body = res_get.json()
        assert body["clientId"] == CLIENT_UUID
        assert body["current"] == {
            "id": None,
            "version": "1.0",
            "keep": "full_recording",
            "termDays": 30,
            "effectiveFrom": None,
            "isDefault": True,
        }
        assert body["history"] == []

        # 2. First custom save differing from implicit 1.0 -> creates version 2.0
        res_put1 = client.put(
            f"/v1/api/master/clients/{CLIENT_UUID}/retention-policy",
            json={"keep": "full_recording", "termDays": 14},
        )
        assert res_put1.status_code == 200
        assert res_put1.headers.get("cache-control") == "no-store"
        body1 = res_put1.json()
        assert body1["changed"] is True
        assert body1["current"]["version"] == "2.0"
        assert body1["current"]["keep"] == "full_recording"
        assert body1["current"]["termDays"] == 14
        assert body1["current"]["isDefault"] is False
        assert len(body1["history"]) == 1
        assert len(cursor.audit_events) == 1

        # 3. Identical PUT is idempotent -> no new version, no extra audit event
        res_same = client.put(
            f"/api/master/clients/{CLIENT_UUID}/retention-policy",
            json={"keep": "full_recording", "termDays": 14},
        )
        assert res_same.status_code == 200
        assert res_same.json()["changed"] is False
        assert res_same.json()["current"]["version"] == "2.0"
        assert len(cursor.policies) == 1
        assert len(cursor.audit_events) == 1

        # 4. Change to metrics_only -> deactivates 2.0 and creates 3.0
        res_put2 = client.put(
            f"/v1/api/master/clients/{CLIENT_UUID}/retention-policy",
            json={"keep": "metrics_only", "termDays": None},
        )
        assert res_put2.status_code == 200
        body2 = res_put2.json()
        assert body2["changed"] is True
        assert body2["current"]["version"] == "3.0"
        assert body2["current"]["keep"] == "metrics_only"
        assert body2["current"]["termDays"] is None
        assert len(body2["history"]) == 2
        assert sum(1 for item in body2["history"] if item["isCurrent"]) == 1
        assert len(cursor.audit_events) == 2
    finally:
        main.app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "payload,expected_status",
    [
        ({"keep": "full_recording", "termDays": None}, 400),
        ({"keep": "full_recording", "termDays": 0}, 400),
        ({"keep": "full_recording", "termDays": -7}, 400),
        ({"keep": "full_recording", "termDays": 366}, 400),
        ({"keep": "metrics_only", "termDays": 30}, 400),
        ({"keep": "full_recording", "termDays": True}, 422),
        ({"keep": "invalid_mode", "termDays": 30}, 422),
        ({"keep": "metrics_only", "termDays": None, "extra": "nope"}, 422),
    ],
)
def test_put_retention_policy_rejects_invalid_inputs(monkeypatch, payload, expected_status):
    cursor = FakeRetentionDbCursor()
    _patch_master_api(monkeypatch, cursor, role="master_config")
    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": MASTER_UUID}
    try:
        client = TestClient(main.app)
        res = client.put(
            f"/v1/api/master/clients/{CLIENT_UUID}/retention-policy",
            json=payload,
        )
        assert res.status_code == expected_status
        if expected_status == 400:
            assert res.headers["content-type"].startswith("application/problem+json")
            assert res.json()["title"] == "invalid_retention_term_days"
        assert len(cursor.policies) == 0
    finally:
        main.app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["spokesperson", "client_admin"])
def test_non_master_roles_cannot_access_master_retention_policy(monkeypatch, role):
    cursor = FakeRetentionDbCursor()
    _patch_master_api(monkeypatch, cursor, role=role)
    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": USER_UUID}
    try:
        client = TestClient(main.app)
        assert client.get(f"/v1/api/master/clients/{CLIENT_UUID}/retention-policy").status_code == 403
        assert (
            client.put(
                f"/v1/api/master/clients/{CLIENT_UUID}/retention-policy",
                json={"keep": "metrics_only", "termDays": None},
            ).status_code
            == 403
        )
    finally:
        main.app.dependency_overrides.clear()


def test_unknown_client_returns_404_problem_json(monkeypatch):
    cursor = FakeRetentionDbCursor()
    _patch_master_api(monkeypatch, cursor, role="master_config")
    main.app.dependency_overrides[main.verify_token] = lambda: {"sub": MASTER_UUID}
    try:
        client = TestClient(main.app)
        res = client.get(f"/v1/api/master/clients/{OTHER_CLIENT_UUID}/retention-policy")
        assert res.status_code == 404
        assert res.headers["content-type"].startswith("application/problem+json")
        assert res.json()["title"] == "client_not_found"
    finally:
        main.app.dependency_overrides.clear()


def test_consent_store_sees_new_policy_version_and_triggers_409_conflict(monkeypatch):
    """After Master publishes v2.0, an in-flight session posting v1.0 gets 409 policy_version_changed."""
    policy_cursor = FakeRetentionDbCursor()
    retention_store.update_client_retention_policy(
        policy_cursor,
        CLIENT_UUID,
        actor_user_id=MASTER_UUID,
        keep="metrics_only",
        term_days=None,
    )

    class CombinedConsentCursor:
        def __init__(self):
            self._row = None

        def execute(self, sql, *params):
            q = _normalized(sql)
            self._row = None
            if "from dbo.session with (updlock, holdlock)" in q:
                self._row = (SESSION_UUID, "created", SESSION_UUID)
            elif "from dbo.retention_policy" in q:
                policy_cursor.execute(sql, *params)
                self._row = policy_cursor.fetchone()
            else:
                raise AssertionError(f"Unexpected SQL: {sql}")
            return self

        def fetchone(self):
            return self._row

    @contextmanager
    def fake_db(_conn_str):
        yield CombinedConsentCursor()

    monkeypatch.setattr(consent_store.store, "database", fake_db)
    monkeypatch.setattr(
        consent_store.store,
        "resolve_user",
        lambda *_a, **_k: {"id": USER_UUID, "client_id": CLIENT_UUID, "role": "spokesperson"},
    )
    monkeypatch.setattr(
        consent_store.spokesperson_store,
        "owned_session",
        lambda *_a, **_k: (SESSION_UUID, "scenario-1", "created", SESSION_UUID),
    )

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
