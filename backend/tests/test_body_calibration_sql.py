"""Opt-in SQL Server integration. Only connects to an explicitly chosen loopback port."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from threading import Barrier
from time import time
from uuid import uuid4
from worker.services.body_reference import load_session_body_reference

from fastapi import HTTPException
import pyodbc
import pytest

from test_body_calibration_receipt import report  # noqa: F401

import body_calibration_migration as migration
import body_calibration_store as body
import master_topics as master
from body_calibration_receipt import ReceiptCodec, ReferenceData, RecheckData


@pytest.fixture
def database(monkeypatch):
    port = os.getenv("BODY_TEST_SQL_PORT")
    password = os.getenv("BODY_TEST_SQL_PASSWORD")
    if not port or not password:
        pytest.skip("Opt-in SQL Server on localhost required")
    if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        pytest.fail("Invalid loopback SQL test port")
    if any(char in password for char in ";{}"):  # refuse a second connection-string field
        pytest.fail("Invalid test password format")
    monkeypatch.delenv("VOXREADY_ENTRA_IDENTITY_ENABLED", raising=False)
    monkeypatch.setattr(body.retention_store, "get_effective_policy",
                        lambda cursor, client: body.spokesperson_store.recording_retention(cursor, client))
    address = f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER=127.0.0.1,{port};UID=sa;PWD={password};TrustServerCertificate=yes"
    name = f"VoxReadyBodyT5_{uuid4().hex}"
    admin = pyodbc.connect(address, autocommit=True, timeout=5)
    admin.execute(f"CREATE DATABASE [{name}]")
    dsn = f"{address};DATABASE={name}"
    try:
        with master.database(dsn) as cursor:
            assert cursor.execute("SELECT DB_NAME()").fetchone()[0] == name
            cursor.execute("""CREATE TABLE dbo.client(id UNIQUEIDENTIFIER PRIMARY KEY,status NVARCHAR(20),is_deleted BIT);
                CREATE TABLE dbo.app_user(id UNIQUEIDENTIFIER PRIMARY KEY,client_id UNIQUEIDENTIFIER,role NVARCHAR(30),
                    is_deleted BIT,account_status NVARCHAR(20),email NVARCHAR(128));
                CREATE TABLE dbo.[session](id UNIQUEIDENTIFIER PRIMARY KEY,user_id UNIQUEIDENTIFIER,
                    client_id UNIQUEIDENTIFIER,scenario_id UNIQUEIDENTIFIER,status NVARCHAR(20),
                    external_session_id NVARCHAR(128),is_deleted BIT);
                CREATE TABLE dbo.retention_policy(client_id UNIQUEIDENTIFIER,version_label NVARCHAR(64),
                    keep NVARCHAR(32),term_days INT,is_current BIT,effective_from DATETIME2);
                CREATE TABLE dbo.consent(id UNIQUEIDENTIFIER DEFAULT NEWID(),session_id UNIQUEIDENTIFIER,
                    accept_recording BIT,acknowledge_deletion BIT);""")
            migration.migrate(cursor)
            migration.verify(cursor)
            migration.rollback_empty(cursor)
            assert cursor.execute("SELECT OBJECT_ID(N'dbo.body_baseline')").fetchone()[0] is None
            migration.migrate(cursor)
            migration.migrate(cursor)
            migration.verify(cursor)
        yield dsn
    finally:
        admin.execute(f"ALTER DATABASE [{name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
        admin.execute(f"DROP DATABASE [{name}]")
        admin.close()


def actor(cursor, client_id, *, role="spokesperson"):
    user_id = str(uuid4())
    cursor.execute("INSERT dbo.app_user VALUES(?,?,?,0,'active',NULL)", user_id, client_id, role)
    return {"oid": user_id}


def organization(cursor):
    company = str(uuid4())
    cursor.execute("INSERT dbo.client VALUES(?,'active',0)", company)
    return company


def session(cursor, user, company):
    session_id = str(uuid4())
    external = f"test-{session_id}"
    cursor.execute("""INSERT dbo.[session]
        (id,user_id,client_id,scenario_id,status,external_session_id,is_deleted)
        VALUES(?,?,?,?, 'consented',?,0)""", session_id, user["oid"], company,
                   str(uuid4()), external)
    cursor.execute("INSERT dbo.consent(session_id,accept_recording,acknowledge_deletion) VALUES(?,1,1)", session_id)
    return session_id, external


def consent(database, user, external):
    return body.record_consent(database, user, external, policy_version="1.0", notice_version=body.NOTICE_VERSION)


def evaluate(database, user, external, report):
    scope = body.authorize_capture(database, user, external)
    codec = ReceiptCodec({"test": b"x" * 32}, "test")
    return codec.verify(codec.issue(scope, str(uuid4()), ReferenceData.model_validate(report)), scope)


def save(database, user, external, evaluated, expected):
    with master.database(database) as cursor:
        return body.save_reference(cursor, user, external, evaluated, expected_revision=expected)


def test_sql_history_isolation_concurrency_and_consent(database, report):
    with master.database(database) as cursor:
        first, other_company = organization(cursor), organization(cursor)
        user, coworker, outsider = actor(cursor, first), actor(cursor, first), actor(cursor, other_company)
        admin = actor(cursor, first, role="client_admin")
        internal, a = session(cursor, user, first)
        _, b = session(cursor, user, first)
        _, c = session(cursor, outsider, other_company)
    assert body.current_reference(database, user) == {"reference": None, "activeRevision": 0}
    with pytest.raises(HTTPException) as missing:
        body.authorize_capture(database, user, a)
    assert missing.value.detail["code"] == "CONSENT_REQUIRED"
    for other in (coworker, outsider):
        with pytest.raises(HTTPException) as forbidden:
            consent(database, other, a)
        assert forbidden.value.status_code == 404
    with pytest.raises(HTTPException) as forbidden:
        body.history(database, admin)
    assert forbidden.value.status_code == 403

    original_ack = consent(database, user, a)
    assert consent(database, user, internal) == original_ack
    consent(database, user, b)
    eval_a, eval_b = evaluate(database, user, a, report), evaluate(database, user, b, report)
    barrier = Barrier(2)

    def create(item):
        external, evaluation = item
        barrier.wait(timeout=10)
        try:
            return save(database, user, external, evaluation, 0)
        except HTTPException as error:
            assert error.detail["code"] == "ACTIVE_REFERENCE_CHANGED"
            return None

    attempts = [(a, eval_a), (b, eval_b)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, attempts))
    winner, = [i for i, result in enumerate(results) if result is not None]
    assert save(database, user, *attempts[winner], 0) == results[winner]
    other_session, other_evaluation = attempts[1 - winner]
    with pytest.raises(HTTPException) as expired:
        save(database, user, other_session, replace(other_evaluation, expires_at=0), 1)
    assert expired.value.detail["code"] == "EVALUATION_EXPIRED"
    second = save(database, user, *attempts[1 - winner], 1)
    assert second["revision"] == 2
    page_one = body.history(database, user, page_size=1)
    assert page_one == {"items": [second], "nextCursor": 2}
    assert body.history(database, user, before=2, page_size=1)["items"] == [results[winner]]
    assert body.current_reference(database, user)["reference"] == second
    assert body.history(database, coworker)["items"] == []
    assert body.history(database, outsider)["items"] == []

    scope, lease = body.acquire_capture(database, user, a)
    assert body.authorize_capture(database, user, a, lease) == scope
    with pytest.raises(HTTPException) as busy:
        body.acquire_capture(database, user, b)
    assert busy.value.status_code == 429
    body.release_capture(database, scope, lease)
    with pytest.raises(HTTPException) as expired_lease:
        body.authorize_capture(database, user, a, lease)
    assert expired_lease.value.detail["code"] == "BODY_CAPTURE_EXPIRED"
    newer_scope, newer_lease = body.acquire_capture(database, user, b)
    body.release_capture(database, scope, lease)
    with pytest.raises(HTTPException) as still_busy:
        body.acquire_capture(database, user, a)
    assert still_busy.value.status_code == 429
    body.release_capture(database, newer_scope, newer_lease)

    with master.database(database) as cursor:
        cursor.execute("INSERT dbo.retention_policy VALUES(?,'2.0','full_recording',30,1,SYSUTCDATETIME())", first)
    with pytest.raises(HTTPException) as changed:
        body.authorize_capture(database, user, a)
    assert changed.value.detail["code"] == "CONSENT_REQUIRED"
    with pytest.raises(RuntimeError, match="contiene datos"), master.database(database) as cursor:
        migration.rollback_empty(cursor)

    consent(database, outsider, c)
    outside_reference = save(database, outsider, c, evaluate(database, outsider, c, report), 0)
    with master.database(database) as cursor:
        body.purge_account_data(cursor, user_id=user["oid"], client_id=first)
    assert body.current_reference(database, user)["reference"] is None
    assert body.current_reference(database, outsider)["reference"] == outside_reference


def signed_capture(database, user, external, report, codec):
    scope = body.authorize_capture(database, user, external)
    return codec.issue(scope, str(uuid4()), ReferenceData.model_validate(report))


def signed_recheck(database, user, external, reference, codec):
    scope = body.authorize_capture(database, user, external)
    available = [name for name, measure in reference["measures"].items() if measure["status"] == "observed"]
    recheck = {
        "referenceId": reference["id"], "referencePolicyVersion": reference["referencePolicyVersion"],
        "recheckPolicyVersion": "seated-recheck-draft-v1", "versions": reference["versions"],
        "status": "valid" if len(available) == 5 else "partial" if available else "unavailable",
        "excludedZones": [], "availableMeasures": available, "framingComparable": True,
        "framing": {"aspectRatio": 16 / 9, "shoulderScale": 0.3,
                    "shoulderCenter": {"x": 0.5, "y": 0.4}, "nose": None},
        "measures": {
            name: {"status": "observed" if name in available else "unavailable",
                   "reason": None if name in available else "insufficient_coverage",
                   "observedMs": 4500 if name in available else 0,
                   "coverage": 0.9 if name in available else 0.0,
                   "sampleCount": 10 if name in available else 0}
            for name in reference["measures"]
        },
    }
    return codec.issue_recheck(scope, str(uuid4()), RecheckData.model_validate(recheck))


def test_immutable_binding_atomic_create_reuse_and_later_reference(database, report, monkeypatch):
    codec = ReceiptCodec({"test": b"x" * 32}, "test")
    with master.database(database) as cursor:
        company = organization(cursor)
        user, other = actor(cursor, company), actor(cursor, company)
        a_id, a = session(cursor, user, company)
        b_id, b = session(cursor, user, company)
        _, c = session(cursor, user, company)
        cursor.execute("UPDATE dbo.[session] SET body_calibration_contract_version=? WHERE id IN (?,?)",
                       body.BODY_CONTRACT_VERSION, a_id, b_id)
    assert body.get_binding(database, user, a) == {"bindingStatus": "pending"}
    with master.database(database) as cursor:
        with pytest.raises(HTTPException) as required:
            body.require_binding(cursor, a_id)
        assert required.value.detail["code"] == "BODY_REFERENCE_REQUIRED"
    for external in (a, b, c):
        consent(database, user, external)
    payload_a = {"action": "create_and_bind", "expectedActiveRevision": 0,
                 "evaluationReceipt": signed_capture(database, user, a, report, codec)}
    key = str(uuid4())
    original = body.confirm_binding(database, user, a, payload_a, key, codec)
    assert original["referenceRevision"] == 1
    assert original["mode"] == "personal" and original["bindingStatus"] == "fixed"
    assert body.get_binding(database, user, a) == original
    with master.database(database) as cursor:
        body.require_binding(cursor, a_id)
        cursor.execute("UPDATE dbo.[session] SET status='analyzing' WHERE id=?", a_id)
    with monkeypatch.context() as clock:
        clock.setattr(body, "time", lambda: time() + 1200)
        assert body.confirm_binding(database, user, a, payload_a, key, codec) == original
    with pytest.raises(HTTPException) as foreign:
        body.get_binding(database, other, a)
    assert foreign.value.status_code == 404

    current = body.current_reference(database, user)["reference"]
    assert body.reference_for_recheck(database, user, b, current["id"]) == current
    payload_b = {"action": "reuse", "expectedActiveRevision": 1,
                 "evaluationReceipt": signed_recheck(database, user, b, current, codec)}
    reused = body.confirm_binding(database, user, b, payload_b, str(uuid4()), codec)
    assert reused["referenceId"] == original["referenceId"]
    assert reused["referenceRevision"] == 1 and reused["recheck"]["status"] == "partial"
    with pytest.raises(HTTPException) as locked:
        body.authorize_capture(database, user, b)
    assert locked.value.detail["code"] == "BODY_REFERENCE_LOCKED"
    payload_c = {"action": "create_and_bind", "expectedActiveRevision": 1,
                 "evaluationReceipt": signed_capture(database, user, c, report, codec)}
    newer = body.confirm_binding(database, user, c, payload_c, str(uuid4()), codec)
    assert newer["referenceRevision"] == 2
    assert body.get_binding(database, user, a) == original
    assert body.get_binding(database, user, b) == reused
    with master.database(database) as cursor:
        for internal in (a_id, b_id):
            handoff = load_session_body_reference(cursor, session_id=internal, user_id=user['oid'], client_id=company)
            assert handoff['referenceId'] == original['referenceId']
            assert handoff['referenceRevision'] == 1
            assert handoff['reference']['measures'] == original['reference']['measures']
        with pytest.raises(LookupError):
            load_session_body_reference(cursor, session_id=a_id, user_id=other['oid'], client_id=company)


def test_concurrent_binding_creates_only_one_reference_and_retries_are_stable(database, report):
    codec = ReceiptCodec({"test": b"x" * 32}, "test")
    with master.database(database) as cursor:
        company = organization(cursor)
        user = actor(cursor, company)
        _, external = session(cursor, user, company)
    consent(database, user, external)
    attempts = [({"action": "create_and_bind", "expectedActiveRevision": 0,
                  "evaluationReceipt": signed_capture(database, user, external, report, codec)}, str(uuid4()))
                for _ in range(2)]
    barrier = Barrier(2)

    def confirm(attempt):
        payload, key = attempt
        barrier.wait(timeout=10)
        try:
            return body.confirm_binding(database, user, external, payload, key, codec)
        except HTTPException as error:
            assert error.detail["code"] == "BODY_REFERENCE_LOCKED"
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(confirm, attempts))
    winner, = [index for index, result in enumerate(outcomes) if result is not None]
    assert len(body.history(database, user)["items"]) == 1
    assert body.confirm_binding(database, user, external, *attempts[winner], codec) == outcomes[winner]
    with pytest.raises(HTTPException) as conflict:
        body.confirm_binding(database, user, external, {"action": "unavailable", "reason": "user_skipped"},
                             attempts[winner][1], codec)
    assert conflict.value.detail["code"] == "IDEMPOTENCY_CONFLICT"


def test_unavailable_binding_preserves_legacy_and_purge_removes_new_links(database):
    codec = ReceiptCodec({"test": b"x" * 32}, "test")
    with master.database(database) as cursor:
        company = organization(cursor)
        user = actor(cursor, company)
        internal, external = session(cursor, user, company)
        body.require_binding(cursor, internal)
        cursor.execute("UPDATE dbo.[session] SET body_calibration_contract_version=? WHERE id=?",
                       body.BODY_CONTRACT_VERSION, internal)
    consent(database, user, external)
    outcome = body.confirm_binding(database, user, external,
                                   {"action": "unavailable", "reason": "vision_unavailable"}, str(uuid4()), codec)
    assert outcome["reference"] is None and outcome["mode"] == "unavailable"
    with master.database(database) as cursor:
        body.require_binding(cursor, internal)
        body.purge_account_data(cursor, user_id=user["oid"], client_id=company)
    assert body.get_binding(database, user, external) == {"bindingStatus": "pending"}
