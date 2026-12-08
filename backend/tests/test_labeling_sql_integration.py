"""Opt-in integration against an isolated, local SQL Server, never Azure.

LABELING_TEST_SQL_CONNECTION must point to 127.0.0.1/localhost. Each test gets
a fresh database with a minimal schema for the real listing joins and payloads.
Only that randomly named database is dropped. No application migrations run.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import sys
import threading
import uuid

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import labeling_api
import labeling_store as store
from test_labeling_store import ACTOR_A, CLIENT_ID, NOW, RUBRIC_ID, snapshot


def identifier(number):
    return str(uuid.UUID(int=number))


@pytest.fixture
def sql_database():
    dsn = os.environ.get("LABELING_TEST_SQL_CONNECTION")
    if not dsn:
        pytest.skip("Opt-in: isolated local SQL Server connection not configured.")
    # Fail closed before connecting; this test is not an Azure/staging runner.
    servers = re.findall(r"(?:^|;)\s*SERVER\s*=\s*([^;]*)", dsn, re.I)
    aliases = re.search(r"(?:^|;)\s*(?:DSN|FILEDSN|ADDRESS|ADDR|NETWORK ADDRESS|DATABASE|INITIAL CATALOG)\s*=", dsn, re.I)
    if len(servers) != 1 or not re.fullmatch(r"(?:127\.0\.0\.1|localhost)(?:,\d+)?", servers[0], re.I) or aliases:
        pytest.fail("SQL integration only accepts an explicit loopback server.")
    pyodbc = pytest.importorskip("pyodbc")
    name = "VoxReadyLabelingT8_" + uuid.uuid4().hex
    admin = pyodbc.connect(dsn, autocommit=True, timeout=5)
    admin.execute(f"CREATE DATABASE [{name}]")

    @contextmanager
    def database(*, autocommit=True):
        conn = pyodbc.connect(dsn + f";DATABASE={name}", autocommit=autocommit, timeout=5)
        try:
            cursor = conn.cursor()
            assert cursor.execute("SELECT DB_NAME()").fetchone()[0] == name
            yield cursor
            if not autocommit:
                conn.commit()
        finally:
            conn.close()

    try:
        with database() as cursor:
            cursor.execute("""
            CREATE TABLE dbo.client(id uniqueidentifier PRIMARY KEY,name nvarchar(200));
            CREATE TABLE dbo.scenario(id uniqueidentifier PRIMARY KEY,title nvarchar(500));
            CREATE TABLE dbo.[session](id uniqueidentifier PRIMARY KEY,user_id uniqueidentifier,
                scenario_id uniqueidentifier,started_at datetime2(3),is_deleted bit);
            CREATE TABLE dbo.report(id uniqueidentifier PRIMARY KEY,generated_at datetime2(3),overall_score decimal(10,3));
            CREATE TABLE dbo.labeling_case(id uniqueidentifier PRIMARY KEY,case_number bigint,
                client_id uniqueidentifier,session_id uniqueidentifier,report_id uniqueidentifier,
                rubric_version_id uniqueidentifier,session_finished_at datetime2(3),queue_reason varchar(30),
                reason_detail_json nvarchar(max),ai_snapshot_json nvarchar(max),snapshot_schema_version int,
                source_status varchar(30),status varchar(30),lock_owner_id uniqueidentifier,
                lock_expires_at datetime2(3),lease_generation bigint,content_revision bigint,
                recording_evidence_path nvarchar(500),recording_sha256 varbinary(32),recording_etag nvarchar(200),
                recording_content_type varchar(100),recording_duration_seconds decimal(10,3));
            CREATE TABLE dbo.labeling_review(id uniqueidentifier PRIMARY KEY,labeling_case_id uniqueidentifier,
                review_no int,reviewer_id uniqueidentifier,submitted_at datetime2(3),is_current bit);
            """)
            cursor.execute("INSERT dbo.client VALUES(?,?)", CLIENT_ID, "Organización sintética")
            cursor.execute("INSERT dbo.scenario VALUES(?,?)", identifier(5000), "Conferencia de calibración")
            for status, offset in (("pending", 0), ("reviewed", 100)):
                for number in range(1, 24):
                    key = number + offset
                    finished = NOW + timedelta(minutes=number)
                    cursor.execute("INSERT dbo.[session] VALUES(?,?,?,?,0)", identifier(1000 + key),
                                   identifier(0xABCDEF00 + key), identifier(5000), finished - timedelta(minutes=4))
                    cursor.execute("INSERT dbo.report VALUES(?,?,?)", identifier(2000 + key), finished, number)
                    cursor.execute("INSERT dbo.labeling_case VALUES(" + ",".join("?" for _ in range(22)) + ")",
                        identifier(key), key, CLIENT_ID, identifier(1000 + key), identifier(2000 + key), RUBRIC_ID,
                        finished, "critical", json.dumps({"kind": "critical"}), json.dumps(snapshot()), 1,
                        "complete", status, None, None, 0, 1, "labeling-evidence/synthetic.webm",
                        bytes.fromhex("ab" * 32), '"synthetic-etag"', "video/webm", 3)
                    if status == "reviewed":
                        cursor.execute("INSERT dbo.labeling_review VALUES(?,?,?,?,?,1)", identifier(3000 + key),
                                       identifier(key), 1, ACTOR_A, finished + timedelta(days=1))
        yield database
    finally:
        # The name is generated here, not taken from an environment or request.
        assert re.fullmatch(r"VoxReadyLabelingT8_[0-9a-f]{32}", name)
        admin.execute(f"ALTER DATABASE [{name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
        admin.execute(f"DROP DATABASE [{name}]")
        admin.close()


@pytest.mark.parametrize("status", ["pending", "reviewed"])
def test_real_sql_pages_hash_and_legacy_limits(sql_database, status):
    with sql_database() as cursor:
        pages = [store.list_cases(cursor, status=status, page=page) for page in (1, 2, 3, 4)]
        assert [len(page["items"]) for page in pages] == [10, 10, 3, 0]
        assert all(page["total"] == page["unfilteredTotal"] == 23 and page["totalPages"] == 3 for page in pages)
        assert len({item["caseId"] for page in pages for item in page["items"]}) == 23
        assert store.count_cases(cursor, status=status) == 23
        code = pages[0]["items"][0]["speakerCode"]
        assert store.list_cases(cursor, status=status, q=code.lower())["total"] == 1
        assert len(store.list_cases(cursor, status=status, limit=3)["items"]) == 3
        assert not cursor.execute("SELECT name FROM tempdb.sys.tables WHERE name LIKE '#labeling_queue_%'").fetchall()


@pytest.mark.parametrize("status", ["pending", "reviewed"])
def test_real_sql_filters_dates_and_six_orders(sql_database, status):
    with sql_database() as cursor:
        assert store.list_cases(cursor, status=status, q="CALIBRACION")["total"] == 23
        for text in ("%", "_", "[", "' OR 1=1 --"):
            assert store.list_cases(cursor, status=status, q=text)["total"] == 0
        for sort in store.LIST_SORTS:
            result = store.list_cases(cursor, status=status, sort=sort)
            values = [item["speakerCode"] if sort.startswith("speaker") else int(item["caseNumber"]) for item in result["items"]]
            assert values == sorted(values, reverse=sort.endswith("desc"))
        # All sessions finish Oct 30; the latest reviews are Oct 31 in Chile.
        for day, expected in (("2026-10-30", 23 if status == "pending" else 0),
                              ("2026-10-31", 23 if status == "reviewed" else 0)):
            result = store.list_cases(cursor, status=status, period_from=day, period_to=day)
            assert result["total"] == expected and result["unfilteredTotal"] == 23
        cursor.execute("UPDATE dbo.labeling_case SET queue_reason='routine',reason_detail_json=? WHERE case_number IN (1,101)", json.dumps({"kind": "routine"}))
        assert store.list_cases(cursor, status=status, q="calibracion", queue_reason="routine")["total"] == 1
        # NULL score goes last in either direction, followed by stable date ties.
        offset = 0 if status == "pending" else 100
        cursor.execute("UPDATE dbo.report SET overall_score=NULL WHERE id=?", identifier(2001 + offset))
        last = store.list_cases(cursor, status=status, sort="score_asc", page=3)
        assert last["items"][-1]["caseNumber"] == str(1 + offset)
        last = store.list_cases(cursor, status=status, sort="score_desc", page=3)
        assert last["items"][-1]["caseNumber"] == str(1 + offset)


def test_real_sql_materialized_values_survive_concurrent_source_changes(sql_database):
    class ConcurrentCursor:
        def __init__(self, cursor):
            self.cursor = cursor

        def execute(self, sql, *params):
            result = self.cursor.execute(sql, *params)
            if "/* labeling:list:pending */" in sql:
                # Another real connection commits between materialization and page SELECT.
                with sql_database() as writer:
                    writer.execute("UPDATE dbo.labeling_case SET status='reviewed' WHERE status='pending'")
                    writer.execute("UPDATE dbo.scenario SET title=N'Cambió después de materializar'")
            return result

        def __getattr__(self, name):
            return getattr(self.cursor, name)

    with sql_database() as cursor:
        result = store.list_cases(ConcurrentCursor(cursor), status="pending")
        assert result["total"] == result["unfilteredTotal"] == 23 and len(result["items"]) == 10
        assert all(item["status"] == "pending" and item["scenario"]["title"] == "Conferencia de calibración" for item in result["items"])
        assert store.count_cases(cursor, status="pending") == 0


def test_real_sql_parallel_readers_and_api_serialization(sql_database):
    barrier = threading.Barrier(4)

    def read(page):
        with sql_database() as cursor:
            barrier.wait(timeout=10)
            return store.list_cases(cursor, status="pending", page=page)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(read, (1, 2, 3, 4)))
    assert [len(result["items"]) for result in results] == [10, 10, 3, 0]
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(labeling_api.create_labeling_router(
        verify_token_dependency=lambda: {}, database_factory=sql_database,
        resolve_master=lambda _cursor, _claims: {"id": ACTOR_A, "role": "master_config"},
        issue_recording_url=lambda *_args: "https://synthetic.invalid/video.webm",
    ))
    with TestClient(app) as client:
        for prefix in ("", "/v1"):
            response = client.get(prefix + "/api/master/labeling-cases", params={"page": 3, "limit": 10})
            assert response.status_code == 200, response.text
            payload = response.json()
            assert len(payload["items"]) == 3 and payload["total"] == 23
            assert payload["items"][0]["session"]["finishedAt"].endswith("Z")
            case = client.get(prefix + "/api/master/labeling-cases/" + payload["items"][0]["caseId"])
            assert case.status_code == 200, case.text
            assert case.json()["speakerCode"] == payload["items"][0]["speakerCode"]


def test_real_sql_transactional_cursor_and_cleanup_after_corrupt_review(sql_database):
    # Production database contexts use a transaction rather than autocommit.
    with sql_database(autocommit=False) as cursor:
        assert store.list_cases(cursor, status="pending")["total"] == 23
    with sql_database() as cursor:
        cursor.execute("DELETE dbo.labeling_review WHERE labeling_case_id=?", identifier(101))
        with pytest.raises(store.LabelingStoreError, match="sin revisión"):
            store.list_cases(cursor, status="reviewed")
        assert not cursor.execute("SELECT name FROM tempdb.sys.tables WHERE name LIKE '#labeling_queue_%'").fetchall()
        # The failed list does not mutate historical cases or reviews.
        assert store.count_cases(cursor, status="reviewed") == 23


def test_real_sql_visibility_matches_dashboard_and_null_dates_go_last(sql_database):
    with sql_database() as cursor:
        cursor.execute("UPDATE dbo.labeling_case SET recording_etag=NULL WHERE case_number=1")
        cursor.execute("UPDATE dbo.labeling_case SET source_status='ambiguous' WHERE case_number=2")
        cursor.execute("UPDATE dbo.[session] SET is_deleted=1 WHERE id=?", identifier(1003))
        assert store.count_cases(cursor, status="pending") == 20
        assert store.list_cases(cursor, status="pending")["unfilteredTotal"] == 20
        cursor.execute("UPDATE dbo.labeling_case SET session_finished_at=NULL WHERE case_number=4")
        for sort in ("date_asc", "date_desc"):
            assert store.list_cases(cursor, status="pending", sort=sort, page=2)["items"][-1]["caseNumber"] == "4"
