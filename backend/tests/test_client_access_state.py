"""Read-only company readiness queries against isolated, in-memory SQL tables."""
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import client_store


class Cursor:
    def __init__(self, connection):
        self.cursor = connection.cursor()

    def execute(self, statement, *parameters):
        self.cursor.execute(statement, parameters)
        return self

    @property
    def description(self):
        return self.cursor.description

    def fetchall(self):
        return self.cursor.fetchall()


@pytest.fixture
def database():
    connection = sqlite3.connect(':memory:')
    connection.executescript("""
        ATTACH DATABASE ':memory:' AS dbo;
        CREATE TABLE dbo.client (
            id TEXT, name TEXT, status TEXT, created_at TEXT, updated_at TEXT,
            is_deleted INTEGER, deleted_at TEXT, description TEXT);
        CREATE TABLE dbo.app_user (id TEXT, client_id TEXT, role TEXT, is_deleted INTEGER);
        CREATE TABLE dbo.entra_identity (user_id TEXT);
        CREATE TABLE dbo.legacy_access_profile (user_id TEXT);
        CREATE TABLE dbo.pending_access (client_id TEXT, role TEXT, used_at TEXT);
        INSERT INTO dbo.client VALUES ('company', 'Empresa', 'active', NULL, NULL, 0, NULL, NULL);
        INSERT INTO dbo.client VALUES ('other', 'Otra', 'suspended', NULL, NULL, 0, NULL, NULL);
    """)
    try:
        yield connection
    finally:
        connection.close()


def ready(connection):
    return {item['id']: item['hasActiveAdmin'] for item in client_store.list_clients(Cursor(connection))}


def test_company_and_pending_invitation_do_not_enable_actions(database):
    database.execute("INSERT INTO dbo.pending_access VALUES ('company','client_admin',NULL)")
    assert ready(database) == {'company': False, 'other': False}


@pytest.mark.parametrize('binding', ['entra_identity', 'legacy_access_profile'])
def test_activated_and_legacy_administrators_enable_only_their_company(database, binding):
    database.execute("INSERT INTO dbo.app_user VALUES ('admin','company','client_admin',0)")
    database.execute(f"INSERT INTO dbo.{binding} VALUES ('admin')")
    assert ready(database) == {'company': True, 'other': False}


@pytest.mark.parametrize('role,deleted,bound,expected', [
    ('client_admin', 0, False, False),
    ('client_admin', 1, True, False),
    ('spokesperson', 0, True, False),
    ('master_config', 0, True, False),
    ('client_admin', None, True, True),
])
def test_only_non_deleted_authorized_administrators_enable_actions(database, role, deleted, bound, expected):
    database.execute("INSERT INTO dbo.app_user VALUES ('person','company',?,?)", (role, deleted))
    if bound:
        database.execute("INSERT INTO dbo.entra_identity VALUES ('person')")
    assert ready(database)['company'] is expected


def test_activation_is_reflected_on_next_read_without_changing_company_or_invitation(database):
    assert ready(database)['company'] is False
    database.execute("INSERT INTO dbo.app_user VALUES ('admin','company','client_admin',0)")
    database.execute("INSERT INTO dbo.entra_identity VALUES ('admin')")
    assert ready(database)['company'] is True
    assert len(client_store.list_clients(Cursor(database), 'active')) == 1
    database.execute("UPDATE dbo.app_user SET is_deleted=1 WHERE id='admin'")
    assert ready(database)['company'] is False
