"""Offline API, validation and shared-draft regression tests; never connect to Azure."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
import sys
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main
import rubric_store
import rubric_migration
from schemas.rubric import RubricDraftUpdate, RubricPublishRequest, RubricDiscardRequest

SOURCE = '11111111-1111-4111-8111-111111111111'
ACTOR = '22222222-2222-4222-8222-222222222222'
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
KEYS = ['expression', 'voice', 'coherence', 'empathy']


def payload(**changes):
    return {
        'sourceVersionId': SOURCE, 'draftId': None, 'revision': 0,
        'areas': [dict(areaKey=key, weight=25,
                       descriptors={'high': '  Alto observable  ', 'medium': 'Parcial', 'low': 'Brechas'})
                  for key in KEYS], **changes,
    }


class Cursor:
    """Stateful SQL boundary fake so each request sees earlier committed edits."""
    def __init__(self):
        self.latest = SOURCE
        self.versions = {SOURCE: ('v1', NOW)}
        self.areas = {SOURCE: [(str(uuid.uuid4()), key, key, 'Canal', 'Criterios', 25) for key in KEYS]}
        self.descriptors = {}
        self.draft = None
        self.calls = []
        self.publications = []
        self.result = []

    def execute(self, sql, *args):
        self.calls.append((sql, args))
        text = ' '.join(sql.split())
        self.result = []
        if 'sp_getapplock' in text:
            return self
        if text.startswith('SELECT TOP 1 id FROM dbo.rubric_version'):
            self.result = [(self.latest,)]
        elif text.startswith('SELECT id,version_label,published_at'):
            version = self.versions.get(str(args[0]))
            self.result = [(str(args[0]), *version)] if version else []
        elif text.startswith('SELECT id FROM dbo.rubric_version WHERE version_label='):
            self.result = [(key,) for key, value in self.versions.items() if value[0] == args[0]]
        elif text.startswith('SELECT id,area_key,name,channel,criteria,weight'):
            self.result = self.areas[str(args[0])]
        elif text.startswith('SELECT d.rubric_area_id,d.level,d.description'):
            self.result = [(row[0], level, value) for row in self.areas[str(args[0])]
                           for level, value in self.descriptors.get(row[0], {}).items()]
        elif text.startswith('SELECT id,source_version_id,version_label,revision,areas_json,updated_at'):
            self.result = [self.draft] if self.draft else []
        elif text.startswith('INSERT INTO dbo.rubric_edit_draft'):
            draft_id, source_id, label, raw, _actor = args
            self.draft = (draft_id, source_id, label, 1, raw, NOW)
        elif text.startswith('UPDATE dbo.rubric_edit_draft'):
            self.draft = (*self.draft[:3], self.draft[3] + 1, args[0], NOW)
        elif text.startswith('DELETE FROM dbo.rubric_edit_draft'):
            self.draft = None
        elif text.startswith('SELECT id,area_key FROM dbo.rubric_area'):
            self.result = [(row[0], row[1]) for row in self.areas[str(args[0])]]
        elif text.startswith('DELETE FROM dbo.rubric_descriptor'):
            for row in self.areas[str(args[0])]:
                self.descriptors.pop(row[0], None)
        elif text.startswith('UPDATE dbo.rubric_area SET weight='):
            for version, rows in self.areas.items():
                self.areas[version] = [(*row[:5], args[0]) if row[0] == args[1] else row for row in rows]
        elif text.startswith('INSERT INTO dbo.rubric_descriptor'):
            self.descriptors.setdefault(args[0], {})[args[1]] = args[2]
        elif text.startswith('INSERT INTO dbo.rubric_publication'):
            self.publications.append(args)
        elif text.startswith('INSERT INTO dbo.rubric_metric_value'):
            pass
        else:
            raise AssertionError(text)
        return self

    def fetchone(self):
        return self.result[0] if self.result else None

    def fetchall(self):
        return self.result


@pytest.fixture
def cursor(monkeypatch):
    cursor = Cursor()

    def clone(db, source, *, notes, label):
        target = str(uuid.uuid4())
        db.versions[target] = (label, NOW)
        db.areas[target] = [(str(uuid.uuid4()), *area[1:]) for area in db.areas[source]]
        db.latest = target
        return target

    monkeypatch.setattr(rubric_store.metrics_store, 'clone_published', clone)
    monkeypatch.setattr(rubric_store.metrics_store, '_version', lambda *_args: {'metrics': 'complete'})
    return cursor


def test_two_masters_cannot_overwrite_each_other(cursor):
    first = rubric_store.save_draft(cursor, RubricDraftUpdate(**payload()), ACTOR)
    data = payload(draftId=first['id'], revision=first['revision'])
    data['areas'][0]['descriptors']['high'] = 'Nueva conducta observable'
    second = rubric_store.save_draft(cursor, RubricDraftUpdate(**data), ACTOR)
    assert second['revision'] == 2
    with pytest.raises(HTTPException) as error:
        rubric_store.save_draft(cursor, RubricDraftUpdate(**data), ACTOR)
    assert error.value.status_code == 409
    assert rubric_store.current(cursor)['draft']['areas'][0]['descriptors']['high'] == 'Nueva conducta observable'


def test_two_simultaneous_initial_saves_create_only_one_global_draft(cursor):
    rubric_store.save_draft(cursor, RubricDraftUpdate(**payload()), ACTOR)
    with pytest.raises(HTTPException) as error:
        rubric_store.save_draft(cursor, RubricDraftUpdate(**payload()), ACTOR)
    assert error.value.status_code == 409
    assert len([sql for sql, _ in cursor.calls if 'INSERT INTO dbo.rubric_edit_draft' in sql]) == 1


def test_publish_preserves_history_copies_metrics_and_persists_twelve_descriptors(cursor):
    historical = deepcopy(cursor.areas[SOURCE])
    draft = rubric_store.save_draft(cursor, RubricDraftUpdate(**payload()), ACTOR)
    result = rubric_store.publish_draft(cursor, RubricPublishRequest(version=draft['version'], revision=1), ACTOR)
    assert result['id'] != SOURCE and result['status'] == 'published'
    assert result['languages'] == ['es'] and result['draft'] is None
    assert cursor.areas[SOURCE] == historical
    assert len(cursor.descriptors) == 4
    assert all(d == {'high': 'Alto observable', 'medium': 'Parcial', 'low': 'Brechas'} for d in cursor.descriptors.values())
    assert any('INSERT INTO dbo.rubric_metric_value' in sql and args == (result['id'], SOURCE) for sql, args in cursor.calls)
    assert cursor.publications[0][2:] == (ACTOR, draft['id'], 1)
    assert rubric_store.current(cursor, 'v1')['id'] == SOURCE
    with pytest.raises(HTTPException) as error:
        rubric_store.publish_draft(cursor, RubricPublishRequest(version=draft['version'], revision=1), ACTOR)
    assert error.value.status_code == 409


def test_metrics_publication_invalidates_rubric_draft_and_it_can_be_discarded(cursor):
    draft = rubric_store.save_draft(cursor, RubricDraftUpdate(**payload()), ACTOR)
    cursor.latest = '33333333-3333-4333-8333-333333333333'
    with pytest.raises(HTTPException) as error:
        rubric_store.publish_draft(cursor, RubricPublishRequest(version=draft['version'], revision=1), ACTOR)
    assert error.value.status_code == 409
    assert cursor.publications == []
    with pytest.raises(HTTPException):
        rubric_store.discard_draft(cursor, RubricDiscardRequest(draftId=draft['id'], revision=2))
    rubric_store.discard_draft(cursor, RubricDiscardRequest(draftId=draft['id'], revision=1))
    assert cursor.draft is None and SOURCE in cursor.versions


@pytest.mark.parametrize('weight', [0, 4, 61, 65, 21, 25.0, True, '25'])
def test_weights_are_strict_integers_in_approved_range_and_step(weight):
    data = payload()
    data['areas'][0]['weight'] = weight
    with pytest.raises(ValidationError):
        RubricDraftUpdate(**data)


@pytest.mark.parametrize('change', ['duplicate', 'missing', 'sum', 'empty', 'long', 'server-field', 'language'])
def test_incomplete_or_unauthorized_fields_are_rejected(change):
    data = payload()
    if change == 'duplicate':
        data['areas'][1]['areaKey'] = 'expression'
    elif change == 'missing':
        del data['areas'][0]['descriptors']['low']
    elif change == 'sum':
        data['areas'][0]['weight'] = 30
    elif change in ('empty', 'long'):
        data['areas'][0]['descriptors']['high'] = '  ' if change == 'empty' else 'a' * 1001
    elif change == 'server-field':
        data['areas'][0]['name'] = 'No editable'
    else:
        data['languages'] = ['en']
    with pytest.raises(ValidationError):
        RubricDraftUpdate(**data)


def test_reevaluation_is_not_supported():
    with pytest.raises(ValidationError):
        RubricPublishRequest(version='v2', revision=1, reevaluate=True)


def test_unicode_descriptors_fit_sql_nvarchar_capacity():
    data = payload()
    data['areas'][0]['descriptors']['high'] = '🙂' * 501
    with pytest.raises(ValidationError):
        RubricDraftUpdate(**data)


@pytest.fixture
def client(cursor, monkeypatch):
    @contextmanager
    def database(_):
        before = deepcopy(cursor.__dict__)
        try:
            yield cursor
        except Exception:
            cursor.__dict__.update(before)
            raise

    monkeypatch.setattr(main.master_store, 'database', database)
    monkeypatch.setattr(main.master_store, 'resolve_user', lambda *_args, **_kwargs: {'id': ACTOR})
    main.app.dependency_overrides[main.verify_token] = lambda: {'sub': ACTOR}
    with TestClient(main.app) as client:
        yield client
    main.app.dependency_overrides.clear()


def test_api_roundtrip_reload_publish_and_historical_lookup(client):
    assert client.get('/v1/master/rubric').json()['draft'] is None
    saved = client.put('/v1/master/rubric', json=payload())
    assert saved.status_code == 200
    assert saved.headers['cache-control'] == 'no-store'
    draft = saved.json()
    assert client.get('/v1/master/rubric').json()['draft']['id'] == draft['id']
    stale = client.put('/v1/master/rubric', json=payload())
    assert stale.status_code == 409
    published = client.post('/v1/master/rubric/publish', json={'version': draft['version'], 'revision': 1})
    assert published.status_code == 200
    assert published.json()['status'] == 'published'
    assert client.get('/v1/master/rubric?version=v1').json()['id'] == SOURCE
    assert client.get('/v1/master/rubric?version=unknown').status_code == 404


def test_unauthenticated_requests_never_reach_the_rubric_store(client, monkeypatch):
    main.app.dependency_overrides.pop(main.verify_token)
    monkeypatch.setattr(rubric_store, 'current', lambda *_args: pytest.fail('unauthenticated store access'))
    assert client.get('/v1/master/rubric').status_code == 401


@pytest.mark.parametrize('prefix', ['/v1', '/api', '/v1/api'])
def test_all_routes_authorize_database_role_before_store_access(client, monkeypatch, prefix):
    def reject(*_args, **kwargs):
        assert kwargs['master'] is True
        raise HTTPException(403, 'Se requiere master_config.')

    monkeypatch.setattr(main.master_store, 'resolve_user', reject)
    base = prefix + '/master/rubric'
    assert client.get(base).status_code == 403
    assert client.put(base, json=payload()).status_code == 403
    assert client.post(base + '/publish', json={'version': 'v2', 'revision': 1}).status_code == 403
    assert client.request('DELETE', base, json={'draftId': ACTOR, 'revision': 1}).status_code == 403


def test_database_failure_rolls_back_publication_and_draft_is_recoverable(client, cursor, monkeypatch):
    draft = client.put('/v1/master/rubric', json=payload()).json()
    original = cursor.execute

    def fail_audit(sql, *args):
        if 'INSERT INTO dbo.rubric_publication' in sql:
            raise HTTPException(503, 'No se pudo publicar.')
        return original(sql, *args)

    monkeypatch.setattr(cursor, 'execute', fail_audit)
    response = client.post('/v1/master/rubric/publish', json={'version': draft['version'], 'revision': 1})
    assert response.status_code == 503
    assert cursor.latest == SOURCE and cursor.draft[0] == draft['id']


def test_migration_is_additive_without_fabricated_descriptor_values():
    steps = '\n'.join(rubric_migration.SCHEMA_STEPS)
    assert 'CHECK(draft_slot=1)' in steps and 'ISJSON(areas_json)' in steps
    assert 'REFERENCES dbo.app_user(id)' in steps
    assert 'INSERT INTO' not in steps and 'DROP TABLE' not in steps
