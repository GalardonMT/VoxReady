"""T3 query behavior without Azure. SQLite runs the production ranking/filter
statement against a frozen fixture population; source SELECT INTO, SQL Server
hashing/collations and real concurrent readers still need the SQL integration gate.
"""

from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata
import uuid

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import labeling_store as store
from test_labeling_store import CASE_COLUMNS, NOW, case_row


def folded(value):
    return "".join(char for char in unicodedata.normalize("NFD", value.casefold())
                   if not unicodedata.combining(char))


class QueryCursor:
    """Driver double: freeze full rows, run the actual page SELECT in SQLite.

    Only COUNT_BIG is adapted to SQLite's 64-bit COUNT; CHARINDEX is
    supplied as a function. This is evidence for relational query behavior,
    not a claim that SQLite validates T-SQL's materialization/hash syntax.
    """
    def __init__(self, rows, *, uppercase=False, after_snapshot=None):
        self.source = rows
        self.uppercase = uppercase
        self.after_snapshot = after_snapshot
        self.statements = []
        self.description = []
        self.db = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES, check_same_thread=False)
        self.db.create_collation("Latin1_General_100_CI_AI", lambda a, b: (folded(a) > folded(b)) - (folded(a) < folded(b)))
        self.db.create_collation("Latin1_General_100_CI_AS", lambda a, b: (a.casefold() > b.casefold()) - (a.casefold() < b.casefold()))
        self.db.create_collation("Latin1_General_100_BIN2", lambda a, b: (a > b) - (a < b))
        self.db.create_function("CHARINDEX", 2, lambda needle, text: folded(text).find(folded(needle)) + 1 if text is not None else None)
        self.result = None

    def execute(self, sql, *params):
        self.statements.append((sql, params))
        self.result = None
        if "labeling:clock" in sql:
            self.scalar = (NOW,)
        elif "labeling:list:uuid-format" in sql:
            self.scalar = (params[0].upper() if self.uppercase else uuid.UUID(params[0]),)
        elif "labeling:list:create" in sql:
            assert not params and "TOP (0)" in sql
        elif "labeling:list:pending" in sql or "labeling:list:reviewed" in sql:
            table = re.search(r"INTO (#labeling_queue_[0-9a-f]+)", sql).group(1)
            self.table = table[1:]
            dates = {"session_finished_at", "lock_expires_at", "started_at", "report_generated_at", "latest_submitted_at", "current_submitted_at"}
            numeric = {"case_number", "overall_score", "latest_review_no", "current_review_no", "lease_generation", "content_revision", "snapshot_schema_version", "recording_duration_seconds"}
            columns = [f'{name} {"timestamp" if name in dates else "numeric" if name in numeric else "blob" if name == "recording_sha256" else "text"}' for name in CASE_COLUMNS]
            self.db.execute(f'CREATE TABLE {self.table} ({",".join(columns)}, speaker_code text)')
            status = params[0]
            for values in list(self.source):
                row = dict(zip(CASE_COLUMNS, values))
                if row["status"] != status:
                    continue
                if status == "pending" and not store._is_reviewable_source(row):
                    continue
                values = list(values)
                if self.uppercase:
                    values[22] = str(values[22]).upper()
                code = store._pseudonym("VOC", values[22])
                self.db.execute(f'INSERT INTO {self.table} VALUES ({",".join("?" for _ in range(len(values) + 1))})', (*values, code))
            if self.after_snapshot:
                self.after_snapshot(self.source)
        elif "labeling:list:page" in sql or "labeling:list:integrity" in sql:
            sql = re.sub(r"#labeling_queue_([0-9a-f]+)", r"labeling_queue_\1", sql)
            sql = sql.replace("COUNT_BIG(", "COUNT(")
            self.result = self.db.execute(sql, params)
            self.description = self.result.description
        elif sql.startswith("DROP TABLE IF EXISTS"):
            self.db.execute(sql.replace("#labeling_queue_", "labeling_queue_"))
        else:
            raise AssertionError(sql)
        return self

    def fetchone(self):
        if self.result is None:
            return self.scalar
        return self.result.fetchone()

    def fetchall(self):
        return self.result.fetchall()


@pytest.fixture
def cursor_factory():
    cursors = []
    def create(rows, **kwargs):
        cursor = QueryCursor(rows, **kwargs)
        cursors.append(cursor)
        return cursor
    yield create
    for cursor in cursors:
        cursor.db.close()


def population(status="pending", count=23):
    rows = []
    for index in range(1, count + 1):
        row = dict(zip(CASE_COLUMNS, case_row(
            status=status, reviewed=status == "reviewed",
            case_id=str(uuid.UUID(int=index)), finished=NOW + timedelta(minutes=index),
        )))
        row.update(case_number=index, speaker_id=str(uuid.UUID(int=0xABCDEF00 + index)),
                   overall_score=index, scenario_title="Conferencia de calibración")
        if status == "reviewed":
            row.update(latest_review_id=str(uuid.UUID(int=100 + index)))
        rows.append(tuple(row[key] for key in CASE_COLUMNS))
    return rows


def query(cursor, **options):
    return store.list_cases(cursor, now=NOW, **{"status": "pending", **options})


@pytest.mark.parametrize("status", ["pending", "reviewed"])
def test_pages_cover_all_23_cases_without_overlap_and_keep_empty_page_totals(cursor_factory, status):
    cursor = cursor_factory(population(status))
    pages = [query(cursor, status=status, page=page) for page in (1, 2, 3, 4)]
    assert [len(page["items"]) for page in pages] == [10, 10, 3, 0]
    assert all(page["total"] == page["unfilteredTotal"] == 23 and page["totalPages"] == 3 for page in pages)
    assert [item["caseNumber"] for page in pages for item in page["items"]] == list(map(str, range(23, 0, -1)))
    assert pages[-1]["page"] == 4
    assert cursor.db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'labeling_queue_%'").fetchall() == []
    creates = [(sql, params) for sql, params in cursor.statements if "labeling:list:create" in sql]
    assert len(creates) == 4 and all(not params for _, params in creates)
    assert all("INSERT INTO #labeling_queue_" in sql for sql, _ in cursor.statements
               if "labeling:list:pending" in sql or "labeling:list:reviewed" in sql)


@pytest.mark.parametrize("q", ["1", "#1", "00001"])
def test_exact_case_number_search_can_find_a_case_beyond_first_page(cursor_factory, q):
    rows = population()
    # Remove incidental code matches so these examples isolate numeric search.
    for index, values in enumerate(rows):
        values = list(values)
        seed = index + 1
        while "1" in store._pseudonym("VOC", str(uuid.UUID(int=seed))):
            seed += 100
        values[22] = str(uuid.UUID(int=seed))
        rows[index] = tuple(values)
    cursor = cursor_factory(rows)
    result = query(cursor, q=q)
    assert [item["caseNumber"] for item in result["items"]] == ["1"]


@pytest.mark.parametrize("uppercase", [False, True])
def test_search_by_returned_speaker_code_and_partial_code(cursor_factory, uppercase):
    rows = population()
    canonical = rows[0][22].lower()
    code = "VOC-" + hashlib.sha256(f"voxready-labeling-v1:{canonical}".encode("ascii")).hexdigest()[:8].upper()
    for q in (code.lower(), code[4:].lower()):
        result = query(cursor_factory(rows, uppercase=uppercase), q=q)
        assert [item["caseNumber"] for item in result["items"]] == ["1"]
        assert result["items"][0]["speakerCode"] == code


def test_search_by_speaker_name_is_accent_insensitive(cursor_factory):
    rows = population()
    named = list(rows[0]); named[-1] = "María José"; rows[0] = tuple(named)
    result = query(cursor_factory(rows), q="MARIA JOSE")
    assert [item["caseNumber"] for item in result["items"]] == ["1"]
    assert result["items"][0]["speakerName"] == "María José"


def test_search_by_company_name_is_accent_insensitive(cursor_factory):
    rows = population()
    named = list(rows[0]); named[21] = "Compañía Álamo"; rows[0] = tuple(named)
    result = query(cursor_factory(rows), q="COMPANIA ALAMO")
    assert [item["caseNumber"] for item in result["items"]] == ["1"]
    assert result["items"][0]["client"]["displayName"] == "Compañía Álamo"


def test_combined_filters_counts_and_accent_insensitive_title(cursor_factory):
    rows = population()
    for index in range(0, len(rows), 2):
        row = list(rows[index])
        row[6], row[7] = "routine", json.dumps({"kind": "routine", "selectionRule": "control"})
        rows[index] = tuple(row)
    result = query(cursor_factory(rows), q="CALIBRACION", queue_reason="critical", period_from="2026-10-30", period_to="2026-10-30")
    assert result["total"] == 11 and result["unfilteredTotal"] == 23
    empty = query(cursor_factory(rows), q="escenario inexistente", queue_reason="routine")
    assert empty["items"] == [] and empty["total"] == empty["totalPages"] == 0
    assert empty["unfilteredTotal"] == 23


@pytest.mark.parametrize("text", ["%", "_", "[", "' OR 1=1 --", "99999999999999999999999999999"])
def test_search_characters_are_literal_and_never_interpolated(cursor_factory, text):
    cursor = cursor_factory(population())
    assert query(cursor, q=text)["total"] == 0
    sql, params = next((sql, params) for sql, params in cursor.statements if "labeling:list:page" in sql)
    assert params[:4] == (text, text, text, text) and sql.count("?") == len(params)
    if len(text) > 1:
        assert text not in sql


@pytest.mark.parametrize("sort,expected", [("score_asc", [1, 2, 3]), ("score_desc", [3, 2, 1]), ("date_asc", [1, 2, 3]), ("date_desc", [3, 2, 1])])
def test_numeric_and_date_order_with_null_scores_last(cursor_factory, sort, expected):
    rows = population(count=4)
    row = list(rows[-1]); row[26] = None; rows[-1] = tuple(row)
    result = query(cursor_factory(rows), sort=sort)
    numbers = list(map(lambda item: int(item["caseNumber"]), result["items"]))
    assert numbers == (expected + [4] if sort.startswith("score") else sorted([1, 2, 3, 4], reverse=sort == "date_desc"))


@pytest.mark.parametrize("sort", ["speaker_asc", "speaker_desc"])
def test_speaker_order_follows_visible_code_and_date_breaks_ties(cursor_factory, sort):
    rows = population(count=4)
    one = list(rows[0]); one[22] = rows[1][22]; rows[0] = tuple(one)
    result = query(cursor_factory(rows), sort=sort)
    codes = [item["speakerCode"] for item in result["items"]]
    assert codes == sorted(codes, reverse=sort == "speaker_desc")
    tied = [item["caseNumber"] for item in result["items"] if item["speakerCode"] == store._pseudonym("VOC", rows[0][22])]
    assert tied == ["2", "1"]


def test_snapshot_keeps_counts_and_values_when_source_changes(cursor_factory):
    rows = population()
    cursor = cursor_factory(rows, after_snapshot=lambda source: source.clear())
    result = query(cursor)
    assert rows == [] and result["total"] == 23 and len(result["items"]) == 10
    assert not any("labeling:list:count" in sql for sql, _ in cursor.statements)


def test_empty_population_and_smaller_legacy_limit(cursor_factory):
    result = query(cursor_factory([]))
    assert result == {"items": [], "total": 0, "limit": 10, "page": 1, "totalPages": 0, "unfilteredTotal": 0}
    result = query(cursor_factory(population()), limit=3, page=2)
    assert [item["caseNumber"] for item in result["items"]] == ["20", "19", "18"]
    assert result["limit"] == 3 and result["totalPages"] == 8


def test_blank_query_does_not_filter_and_private_fields_are_not_searched(cursor_factory):
    assert query(cursor_factory(population()), q="  ")["total"] == 23
    for text in (population()[0][22], population()[0][3], "victim_recog"):
        assert query(cursor_factory(population()), q=text)["total"] == 0


def test_visibility_is_shared_and_is_not_expanded_by_filters(cursor_factory):
    rows = population(count=3)
    invalid = list(rows[0]); invalid[16] = None; rows[0] = tuple(invalid)
    ambiguous = list(rows[1]); ambiguous[10] = "ambiguous"; rows[1] = tuple(ambiguous)
    cursor = cursor_factory(rows)
    result = query(cursor, q="conferencia")
    assert result["total"] == result["unfilteredTotal"] == 1
    sql = next(sql for sql, _ in cursor.statements if "labeling:list:pending" in sql)
    assert store._CASE_JOINS in sql and store._case_visibility_clause("pending") in sql
    assert "UPDLOCK" not in sql and "HOLDLOCK" not in sql
    assert not any("UPDATE dbo" in sql or "INSERT INTO dbo" in sql or "SET TRANSACTION" in sql for sql, _ in cursor.statements)


@pytest.mark.parametrize("status", ["pending", "reviewed"])
def test_date_boundaries_use_session_or_review_date(cursor_factory, status):
    rows = population(status, count=4)
    instants = [datetime(2026, 12, 1, 2, 59, 59), datetime(2026, 12, 1, 3), datetime(2026, 12, 8, 2, 59, 59), datetime(2026, 12, 8, 3)]
    column = 5 if status == "pending" else 30
    for index, instant in enumerate(instants):
        row = list(rows[index]); row[column] = instant; rows[index] = tuple(row)
    result = query(cursor_factory(rows), status=status, period_from="2026-12-01", period_to="2026-12-07")
    assert [item["caseNumber"] for item in result["items"]] == ["3", "2"]
    assert result["total"] == 2 and result["unfilteredTotal"] == 4


@pytest.mark.parametrize("day,hours,start", [("2026-09-06", 23, datetime(2026, 9, 6, 4)), ("2026-04-04", 25, datetime(2026, 4, 4, 3)), ("2026-12-07", 24, datetime(2026, 12, 7, 3))])
def test_calendar_days_include_dst_gaps_and_overlaps(day, hours, start):
    actual_start, end = store._list_date_bounds(day, day)
    assert actual_start == start and end - actual_start == timedelta(hours=hours)


def test_one_sided_calendar_bounds_are_allowed():
    assert store._list_date_bounds("2026-12-01", None) == (datetime(2026, 12, 1, 3), None)
    assert store._list_date_bounds(None, "2026-12-07") == (None, datetime(2026, 12, 8, 3))


@pytest.mark.parametrize("options,field", [
    ({"page": 0}, "page"), ({"page": True}, "page"), ({"page": 2147483648}, "page"),
    ({"limit": 11}, "limit"), ({"limit": 1.5}, "limit"), ({"q": "a" * 121}, "q"),
    ({"q": "\x00"}, "q"), ({"sort": "score; DROP TABLE x"}, "sort"),
    ({"queue_reason": "other"}, "queueReason"), ({"status": "other"}, "status"),
    ({"period_from": "2026-02-30"}, "from"), ({"period_to": "2026-1-01"}, "to"),
    ({"period_to": "9999-12-31"}, "to"), ({"period_from": "2026-12-07", "period_to": "2026-12-01"}, "to"),
])
def test_invalid_parameters_are_rejected_before_database_use(cursor_factory, options, field):
    cursor = cursor_factory([])
    with pytest.raises(store.LabelingStoreError) as error:
        query(cursor, **options)
    assert error.value.status == 422 and error.value.code == "VALIDATION_ERROR"
    assert error.value.context["fieldErrors"][0]["field"] == "query." + field
    assert cursor.statements == []


def test_missing_timezone_is_503_without_utc_fallback(monkeypatch, cursor_factory):
    def missing(_key):
        raise store.ZoneInfoNotFoundError("missing")
    monkeypatch.setattr(store, "ZoneInfo", missing)
    with pytest.raises(store.LabelingStoreError) as error:
        query(cursor_factory([]), period_from="2026-12-01")
    assert error.value.status == 503 and error.value.code == "DEPENDENCY_UNAVAILABLE"


def test_corrupt_review_outside_requested_page_is_not_silently_hidden(cursor_factory):
    rows = population("reviewed")
    broken = list(rows[0]); broken[27] = None; rows[0] = tuple(broken)
    cursor = cursor_factory(rows)
    with pytest.raises(store.LabelingStoreError) as error:
        query(cursor, status="reviewed")
    assert error.value.code == "CORRUPT_CASE"
    assert cursor.statements[-1][0].startswith("DROP TABLE IF EXISTS")


def test_failed_query_preserves_original_error_and_cleans_up(cursor_factory, monkeypatch):
    cursor = cursor_factory(population())
    def fail(**_kwargs):
        raise RuntimeError("injected failure")
    monkeypatch.setattr(store, "_list_predicate", fail)
    with pytest.raises(RuntimeError, match="injected failure"):
        query(cursor)
    assert cursor.statements[-1][0].startswith("DROP TABLE IF EXISTS")


def test_cleanup_failure_does_not_mask_the_original_query_error(cursor_factory, monkeypatch):
    cursor = cursor_factory(population())
    execute = cursor.execute
    def fail_cleanup(sql, *params):
        if sql.startswith("DROP TABLE IF EXISTS"):
            raise RuntimeError("cleanup failure")
        return execute(sql, *params)
    monkeypatch.setattr(cursor, "execute", fail_cleanup)
    def fail_query(**_kwargs):
        raise ValueError("original failure")
    monkeypatch.setattr(store, "_list_predicate", fail_query)
    with pytest.raises(ValueError, match="original failure"):
        query(cursor)


def test_driver_probe_selects_casing_without_changing_hash_encoding(cursor_factory):
    lower = store._speaker_code_sql(cursor_factory([]))
    upper = store._speaker_code_sql(cursor_factory([], uppercase=True))
    assert "LOWER(CONVERT(varchar(36),s.user_id))" in lower
    assert lower == upper
    assert "UPPER(" not in lower
    assert "N'voxready" not in lower and "'SHA2_256'" in lower


def test_dashboard_count_still_counts_entire_visible_population():
    class Cursor:
        def execute(self, sql, *params):
            self.sql, self.params = sql, params
        def fetchone(self):
            return (27,)
    cursor = Cursor()
    assert store.count_cases(cursor, status="pending") == 27
    assert store._CASE_JOINS in cursor.sql and "s.is_deleted=0" in cursor.sql
    assert "TOP" not in cursor.sql and cursor.params == ("pending",)
