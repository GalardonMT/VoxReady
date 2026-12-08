"""HTTP contract tests for Tarea 4 of the labeling queue."""

from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import sys
import uuid

from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
import pytest

import labeling_api


pytestmark = pytest.mark.skipif(
    sys.platform == "win32" and sys.version_info >= (3, 14),
    reason="Starlette TestClient/AnyIO queda bloqueado por socketpair en Python 3.14 para Windows; se ejecuta en el runtime backend soportado.",
)


CASE_ID = "11111111-1111-4111-8111-111111111111"
ACTOR_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
NOW = datetime(2026, 10, 27, 14, 4, 30, tzinfo=timezone.utc)


class Cursor:
    def __init__(self):
        self.statement = ""

    def execute(self, statement, *params):
        self.statement = statement
        return self

    def fetchone(self):
        if "labeling:recording:evidence" in self.statement:
            return (
                CASE_ID, "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
                "labeling-evidence/sealed.webm", None, '"0xETAG"',
                "video/webm", 249.6,
            )
        return None


@contextmanager
def database():
    yield Cursor()


def verify_token(authorization: str | None = Header(None)):
    if not authorization:
        raise HTTPException(403, "Usuario no autenticado.")
    return {"role_hint": authorization.removeprefix("Bearer ")}


def resolve_master(_cursor, claims):
    role = claims["role_hint"]
    if role != "master_config":
        raise HTTPException(403, "Se requiere el rol master_config.")
    return {"id": ACTOR_ID, "role": role, "client_id": None}


def issue_recording_url(_evidence, _expires_at):
    return "https://storage.invalid/sealed.webm?sig=redacted"


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(labeling_api.create_labeling_router(
        verify_token_dependency=verify_token,
        database_factory=database,
        resolve_master=resolve_master,
        issue_recording_url=issue_recording_url,
    ))
    return TestClient(app)


def auth(role="master_config"):
    return {"Authorization": f"Bearer {role}"}


def list_payload():
    return {
        "items": [{
            "caseId": CASE_ID, "caseNumber": "8844", "status": "pending",
            "queueReason": "critical",
            "reasonDetail": {"kind": "critical", "overallScore": 48},
            "client": {"code": "CLI-12345678", "displayName": "Organización"},
            "speakerCode": "VOC-12345678", "scenario": {"title": "Crisis"},
            "session": {"startedAt": NOW, "finishedAt": NOW, "durationSeconds": 250},
            "report": {
                "reportId": "22222222-2222-4222-8222-222222222222",
                "generatedAt": NOW, "overallScore": 48,
            },
            "criticalAreas": [{"areaKey": "empathy", "label": "Empatía", "value": 42}],
            "lease": {"state": "available", "ownerCode": None, "expiresAt": None},
            "latestReview": None,
        }],
        "total": 1, "limit": 10, "page": 1, "totalPages": 1, "unfilteredTotal": 1,
    }


def review_payload():
    return {
        "reviewId": "66666666-6666-4666-8666-666666666666",
        "caseId": CASE_ID, "reviewNo": 1, "reviewerCode": "EXP-12345678",
        "isCurrent": True, "supersedesReviewId": None, "submittedAt": NOW,
        "contentRevision": 2, "overallComment": "Observación experta.",
        "rubricCorrections": [{
            "areaKey": "expression", "aiValue": 85, "correctedValue": 82,
            "comment": "Ajuste justificado.",
        }],
        "metricCorrections": [],
    }


def valid_review_request():
    return {
        "leaseToken": "x" * 32, "leaseGeneration": 1,
        "expectedContentRevision": 1,
        "idempotencyKey": "55555555-5555-4555-8555-555555555555",
        "supersedesReviewId": None, "overallComment": "Observación experta.",
        "rubricCorrections": [{
            "areaId": "44444444-4444-4444-8444-444444444444",
            "correctedValue": 82, "comment": "Ajuste justificado.",
        }],
        "metricCorrections": [],
    }


def test_role_matrix_and_v1_alias(client, monkeypatch):
    monkeypatch.setattr(labeling_api.labeling_store, "list_cases", lambda *_args, **_kwargs: list_payload())
    for role in ("spokesperson", "client_admin"):
        response = client.get("/api/master/labeling-cases", headers=auth(role))
        assert response.status_code == 403
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == "MASTER_ROLE_REQUIRED"
    assert client.get("/api/master/labeling-cases", headers=auth()).status_code == 200
    assert client.get("/v1/api/master/labeling-cases", headers=auth()).status_code == 200


def test_query_validation_is_problem_json(client):
    response = client.get("/api/master/labeling-cases?limit=11", headers=auth())
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert response.headers["content-type"].startswith("application/problem+json")


@pytest.mark.parametrize("path", ["/api/master/labeling-cases", "/v1/api/master/labeling-cases"])
def test_query_options_and_pagination_metadata_reach_both_aliases(client, monkeypatch, path):
    calls = []
    def capture(_cursor, **options):
        calls.append(options)
        return {"items": [], "total": 23, "unfilteredTotal": 30,
                "limit": 10, "page": 4, "totalPages": 3}
    monkeypatch.setattr(labeling_api.labeling_store, "list_cases", capture)
    response = client.get(path, headers=auth(), params={
        "status": "reviewed", "page": 4, "limit": 10, "q": "VOC-12AB",
        "queueReason": "critical", "from": "2026-12-01", "to": "2026-12-07", "sort": "score_asc",
    })
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 23, "unfilteredTotal": 30,
                               "limit": 10, "page": 4, "totalPages": 3}
    assert calls == [{"status": "reviewed", "page": 4, "limit": 10, "q": "VOC-12AB",
                      "queue_reason": "critical", "period_from": "2026-12-01", "period_to": "2026-12-07",
                      "sort": "score_asc", "actor_id": ACTOR_ID}]


def test_existing_query_keeps_default_options_and_item_contract(client, monkeypatch):
    calls = []
    def capture(_cursor, **options):
        calls.append(options)
        return list_payload()
    monkeypatch.setattr(labeling_api.labeling_store, "list_cases", capture)
    response = client.get("/api/master/labeling-cases?status=pending&limit=10", headers=auth())
    assert response.status_code == 200
    assert response.json()["items"][0]["speakerCode"] == "VOC-12345678"
    assert response.json()["items"][0]["session"]["finishedAt"].endswith("Z")
    assert calls[0] == {"status": "pending", "limit": 10, "page": 1, "q": None,
                       "queue_reason": None, "period_from": None, "period_to": None,
                       "sort": "date_desc", "actor_id": ACTOR_ID}


@pytest.mark.parametrize("params,field", [
    ({"page": "0"}, "page"), ({"page": "1.5"}, "page"), ({"page": "2147483648"}, "page"),
    ({"limit": "11"}, "limit"), ({"status": "all"}, "status"), ({"sort": "injected"}, "sort"),
    ({"queueReason": "all"}, "queueReason"), ({"q": "a" * 121}, "q"), ({"q": "\x00"}, "q"),
    ({"from": "2026-02-30"}, "from"), ({"to": "2026-1-01"}, "to"),
    ({"from": "2026-12-07", "to": "2026-12-01"}, "to"), ({"to": "9999-12-31"}, "to"),
])
def test_invalid_list_parameters_have_field_specific_problem_details(client, params, field):
    response = client.get("/api/master/labeling-cases", headers=auth(), params=params)
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    problem = response.json()
    assert problem["code"] == "VALIDATION_ERROR"
    assert problem["context"]["fieldErrors"][0]["field"] == "query." + field


def test_list_options_are_documented_in_openapi(client):
    openapi = client.get("/openapi.json").json()
    operation = openapi["paths"]["/api/master/labeling-cases"]["get"]
    parameters = {item["name"]: item["schema"] for item in operation["parameters"]}
    assert {"status", "limit", "page", "q", "queueReason", "from", "to", "sort"} <= parameters.keys()
    assert parameters["page"]["default"] == 1
    assert set(parameters["sort"]["enum"]) == labeling_api.labeling_store.LIST_SORTS
    response = openapi["components"]["schemas"]["LabelingCaseList"]
    assert {"items", "total", "limit", "page", "totalPages", "unfilteredTotal"} == set(response["required"])


@pytest.mark.parametrize("status", ["pending", "reviewed"])
def test_http_list_serializes_actual_store_page_and_naive_sql_dates_as_utc(client, monkeypatch, status):
    from test_labeling_query import QueryCursor, population
    cursor = QueryCursor(population(status))
    monkeypatch.setattr(labeling_api, "_LABELING_DB", lambda: nullcontext(cursor))
    try:
        response = client.get("/api/master/labeling-cases", headers=auth(), params={"status": status, "page": 3})
        assert response.status_code == 200
        payload = response.json()
        assert payload["total"] == payload["unfilteredTotal"] == 23
        assert [item["caseNumber"] for item in payload["items"]] == ["3", "2", "1"]
        assert payload["page"] == payload["totalPages"] == 3
        for item in payload["items"]:
            assert item["session"]["finishedAt"].endswith("Z")
            assert item["report"]["generatedAt"].endswith("Z")
            if status == "reviewed":
                assert item["latestReview"]["submittedAt"].endswith("Z")
    finally:
        cursor.db.close()


def test_detail_marks_sql_utc_dates_explicitly_for_the_chilean_calendar(client, monkeypatch):
    payload = list_payload()["items"][0]
    naive = NOW.replace(tzinfo=None)
    payload["session"].update(startedAt=naive, finishedAt=naive)
    payload["report"]["generatedAt"] = naive
    payload.update(contentRevision=1, sourceStatus="complete", sourceIssues=[], snapshotSchemaVersion=1,
                   rubric={"rubricVersionId": CASE_ID, "areas": []}, metricGroups=[],
                   recording={"availability": "unavailable", "durationSeconds": None}, currentReview=None)
    monkeypatch.setattr(labeling_api.labeling_store, "get_case_detail", lambda *_args, **_kwargs: payload)
    response = client.get(f"/api/master/labeling-cases/{CASE_ID}", headers=auth())
    assert response.status_code == 200
    assert response.json()["session"]["finishedAt"].endswith("Z")
    assert response.json()["session"]["startedAt"].endswith("Z")
    assert response.json()["report"]["generatedAt"].endswith("Z")


def test_store_conflict_has_stable_problem_contract(client, monkeypatch):
    def conflict(*_args, **_kwargs):
        raise labeling_api.labeling_store.LabelingStoreError(
            "LEASE_CONFLICT", "Otro experto posee la reserva activa.",
            status=409, context={"expiresAt": NOW},
        )
    monkeypatch.setattr(labeling_api.labeling_store, "acquire_lease", conflict)
    response = client.post(
        f"/api/master/labeling-cases/{CASE_ID}/lease",
        headers=auth(), json={"leaseToken": None, "leaseGeneration": None},
    )
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "LEASE_CONFLICT"
    assert body["context"]["expiresAt"].endswith("Z")
    assert "token" not in str(body).lower()


def test_review_creation_and_idempotent_replay(client, monkeypatch):
    calls = iter((False, True))

    def submit(*_args, **_kwargs):
        return {"replayed": next(calls), "review": review_payload()}

    monkeypatch.setattr(labeling_api.labeling_store, "submit_review", submit)
    url = f"/api/master/labeling-cases/{CASE_ID}/reviews"
    assert client.post(url, headers=auth(), json=valid_review_request()).status_code == 201
    replay = client.post(url, headers=auth(), json=valid_review_request())
    assert replay.status_code == 200
    assert replay.json()["reviewId"] == review_payload()["reviewId"]


@pytest.mark.parametrize("prefix", ["", "/v1"])
@pytest.mark.parametrize("sql_date", [NOW.replace(tzinfo=None), NOW.astimezone(timezone(timedelta(hours=-3)))])
def test_lease_creation_and_renewal_serialize_instants_in_utc(client, monkeypatch, prefix, sql_date):
    def acquire(*_args, **_kwargs):
        return {"caseId": CASE_ID, "leaseToken": "x" * 32, "leaseGeneration": 1,
                "contentRevision": 1, "expiresAt": sql_date + timedelta(minutes=20),
                "serverTime": sql_date, "readOnly": False}
    monkeypatch.setattr(labeling_api.labeling_store, "acquire_lease", acquire)
    for body in ({"leaseToken": None, "leaseGeneration": None}, {"leaseToken": "x" * 32, "leaseGeneration": 1}):
        response = client.post(prefix + f"/api/master/labeling-cases/{CASE_ID}/lease", headers=auth(), json=body)
        assert response.status_code == 200
        payload = response.json()
        assert payload["serverTime"] == "2026-10-27T14:04:30Z"
        assert payload["expiresAt"] == "2026-10-27T14:24:30Z"
        start = datetime.fromisoformat(payload["serverTime"])
        end = datetime.fromisoformat(payload["expiresAt"])
        assert end - start == timedelta(minutes=20)


@pytest.mark.parametrize("prefix", ["", "/v1"])
def test_saved_review_replay_and_history_match_case_dates_in_utc(client, monkeypatch, prefix):
    saved = {**review_payload(), "submittedAt": NOW.replace(tzinfo=None)}
    replays = iter((False, True))
    monkeypatch.setattr(labeling_api.labeling_store, "submit_review",
                        lambda *_args, **_kwargs: {"replayed": next(replays), "review": saved})
    monkeypatch.setattr(labeling_api.labeling_store, "list_reviews",
                        lambda *_args, **_kwargs: {"items": [saved], "total": 1})
    case = list_payload()["items"][0]
    case.update(status="reviewed", latestReview={key: saved[key] for key in ("reviewId", "reviewNo", "reviewerCode", "submittedAt")})
    monkeypatch.setattr(labeling_api.labeling_store, "list_cases", lambda *_args, **_kwargs: {**list_payload(), "items": [case]})
    base = prefix + f"/api/master/labeling-cases/{CASE_ID}/reviews"
    for status in (201, 200):
        response = client.post(base, headers=auth(), json=valid_review_request())
        assert response.status_code == status
        assert response.json()["submittedAt"] == "2026-10-27T14:04:30Z"
    history = client.get(base, headers=auth())
    listing = client.get(prefix + "/api/master/labeling-cases?status=reviewed", headers=auth())
    assert history.status_code == listing.status_code == 200
    assert history.json()["items"][0]["submittedAt"] == listing.json()["items"][0]["latestReview"]["submittedAt"] == "2026-10-27T14:04:30Z"


def test_review_rejects_server_owned_fields(client):
    payload = valid_review_request()
    payload["reviewerId"] = ACTOR_ID
    response = client.post(
        f"/api/master/labeling-cases/{CASE_ID}/reviews",
        headers=auth(), json=payload,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_recording_url_is_short_lived_no_store_and_audited(client, monkeypatch):
    audited = []
    monkeypatch.setattr(
        labeling_api.labeling_store, "audit_recording_access",
        lambda *_args, **kwargs: audited.append(kwargs),
    )
    response = client.get(
        f"/api/master/labeling-cases/{CASE_ID}/recording-url", headers=auth()
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["expiresAt"].endswith("Z")
    assert response.json()["url"].startswith("https://storage.invalid/")
    assert audited and "url" not in audited[0]


def test_recording_not_found_maps_to_410(client, monkeypatch):
    class ResourceNotFoundError(Exception):
        pass

    monkeypatch.setattr(labeling_api, "_LABELING_RECORDING_URL", lambda *_: (_ for _ in ()).throw(ResourceNotFoundError()))
    response = client.get(
        f"/api/master/labeling-cases/{CASE_ID}/recording-url", headers=auth()
    )
    assert response.status_code == 410
    assert response.json()["code"] == "RECORDING_RETAINED_OR_DELETED"


def test_openapi_excludes_internal_columns_and_server_owned_review_fields(client):
    serialized = str(client.get("/openapi.json").json()).lower()
    for forbidden in (
        "lock_token_hash", "recording_evidence_path", "recording_sha256",
        "analysis_job_id", "client_id", "speaker_id",
    ):
        assert forbidden not in serialized
    review_schema = client.get("/openapi.json").json()["components"]["schemas"]["ReviewRequest"]
    properties = review_schema["properties"]
    assert not {"aiValue", "reviewerId", "status", "submittedAt", "isCurrent"} & set(properties)
