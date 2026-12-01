"""Global Spanish rubric drafts, optimistic concurrency and immutable publications.

Callers supply an authenticated master and a transaction (master_topics.database).
Both editors serialize publications with the same metrics_store application lock.
"""
import json
import uuid

from fastapi import HTTPException

import metrics_store
from schemas.rubric import RubricDraftUpdate

AREA_KEYS = {'expression', 'voice', 'coherence', 'empathy'}


def _latest_id(cursor):
    cursor.execute("""SELECT TOP 1 id FROM dbo.rubric_version WHERE status='published'
                      ORDER BY published_at DESC,created_at DESC,id DESC""")
    row = cursor.fetchone()
    if not row:
        raise HTTPException(503, 'No hay una rúbrica publicada.')
    return str(row[0])


def _draft(cursor):
    cursor.execute("""SELECT id,source_version_id,version_label,revision,areas_json,updated_at
                      FROM dbo.rubric_edit_draft WHERE draft_slot=1""")
    row = cursor.fetchone()
    if not row:
        return None
    return dict(id=str(row[0]), sourceVersionId=str(row[1]), version=row[2],
                revision=int(row[3]), areas=json.loads(row[4]), updatedAt=row[5].isoformat())


def _areas(cursor, version_id):
    cursor.execute("""SELECT id,area_key,name,channel,criteria,weight FROM dbo.rubric_area
                      WHERE rubric_version_id=? ORDER BY sort_order,id""", version_id)
    areas = [dict(id=str(r[0]), areaKey=r[1], name=r[2], channel=r[3], criteria=r[4],
                  weight=int(r[5]), descriptors={'high': '', 'medium': '', 'low': ''})
             for r in cursor.fetchall()]
    if len(areas) != 4 or {a['areaKey'] for a in areas} != AREA_KEYS:
        raise HTTPException(503, 'La rúbrica debe contener las cuatro áreas de evaluación.')
    cursor.execute("""SELECT d.rubric_area_id,d.level,d.description FROM dbo.rubric_descriptor d
                      JOIN dbo.rubric_area a ON a.id=d.rubric_area_id
                      WHERE a.rubric_version_id=?""", version_id)
    by_id = {a['id']: a for a in areas}
    for area_id, level, text in cursor.fetchall():
        if level in ('high', 'medium', 'low'):
            by_id[str(area_id)]['descriptors'][level] = text
    return areas


def _published(cursor, version_id):
    cursor.execute("""SELECT id,version_label,published_at FROM dbo.rubric_version
                      WHERE id=? AND status='published'""", version_id)
    row = cursor.fetchone()
    if not row:
        raise HTTPException(404, 'Versión de rúbrica no encontrada.')
    return dict(id=str(row[0]), sourceVersionId=str(row[0]), version=row[1], status='published',
                revision=0, publishedAt=row[2].isoformat() if row[2] else None,
                areas=_areas(cursor, str(row[0])), languages=['es'])


def _draft_view(cursor, draft):
    areas = _areas(cursor, draft['sourceVersionId'])
    values = {a['areaKey']: a for a in draft['areas']}
    for area in areas:
        area.update(weight=values[area['areaKey']]['weight'],
                    descriptors=values[area['areaKey']]['descriptors'])
    return {**draft, 'areas': areas, 'status': 'draft', 'languages': ['es'], 'publishedAt': None}


def current(cursor, version=None):
    # A short shared-editor lock gives a coherent published/draft snapshot.
    metrics_store._lock(cursor)
    if version:
        cursor.execute("SELECT id FROM dbo.rubric_version WHERE version_label=? AND status='published'", version)
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, 'Versión de rúbrica no encontrada.')
        return {**_published(cursor, str(row[0])), 'draft': None}
    published = _published(cursor, _latest_id(cursor))
    draft = _draft(cursor)
    return {**published, 'draft': _draft_view(cursor, draft) if draft else None}


def _require_revision(draft, draft_id, revision):
    if not draft or draft['id'].lower() != str(draft_id).lower() or draft['revision'] != revision:
        raise HTTPException(409, 'El borrador cambió. Recarga antes de continuar; tus cambios no se sobrescribieron.')


def save_draft(cursor, payload, actor_id):
    metrics_store._lock(cursor)
    source_id = _latest_id(cursor)
    if source_id.lower() != str(payload.sourceVersionId).lower():
        raise HTTPException(409, 'La versión vigente cambió. Recarga y crea un borrador desde la nueva versión.')
    draft = _draft(cursor)
    if payload.draftId:
        _require_revision(draft, payload.draftId, payload.revision)
        if draft['sourceVersionId'].lower() != source_id.lower():
            raise HTTPException(409, 'El borrador pertenece a una versión anterior. Descártalo para comenzar de nuevo.')
    elif draft:
        raise HTTPException(409, 'Otro configurador creó un borrador global. Recarga para revisarlo.')
    _areas(cursor, source_id)
    raw = json.dumps([a.model_dump() for a in payload.areas], ensure_ascii=False)
    if draft:
        cursor.execute("""UPDATE dbo.rubric_edit_draft SET areas_json=?,revision=revision+1,
                          updated_by=?,updated_at=SYSUTCDATETIME() WHERE draft_slot=1""", raw, actor_id)
    else:
        draft_id = str(uuid.uuid4())
        cursor.execute("""INSERT INTO dbo.rubric_edit_draft
                          (draft_slot,id,source_version_id,version_label,revision,areas_json,updated_by)
                          VALUES(1,?,?,?,1,?,?)""", draft_id, source_id, 'R-' + uuid.uuid4().hex[:16], raw, actor_id)
    return _draft_view(cursor, _draft(cursor))


def discard_draft(cursor, payload):
    metrics_store._lock(cursor)
    draft = _draft(cursor)
    _require_revision(draft, payload.draftId, payload.revision)
    cursor.execute('DELETE FROM dbo.rubric_edit_draft WHERE draft_slot=1')


def publish_draft(cursor, payload, actor_id):
    metrics_store._lock(cursor)
    draft = _draft(cursor)
    if not draft or draft['version'] != payload.version:
        raise HTTPException(409, 'El borrador ya fue publicado, descartado o reemplazado. Recarga la rúbrica.')
    _require_revision(draft, draft['id'], payload.revision)
    if _latest_id(cursor).lower() != draft['sourceVersionId'].lower():
        raise HTTPException(409, 'La rúbrica vigente cambió desde otro editor. Descarta el borrador y revisa la nueva versión.')
    # Revalidate persisted JSON and require all metrics before publishing a complete snapshot.
    validated = RubricDraftUpdate(sourceVersionId=draft['sourceVersionId'], draftId=draft['id'],
                                  revision=draft['revision'], areas=draft['areas'])
    metrics_store._version(cursor, draft['sourceVersionId'])
    version_id = metrics_store.clone_published(cursor, draft['sourceVersionId'],
                                              notes='Pesos y descriptores en español del editor maestro.',
                                              label=draft['version'])
    cursor.execute("""INSERT INTO dbo.rubric_metric_value(rubric_version_id,metric_key,thresholds_json)
                      SELECT ?,metric_key,thresholds_json FROM dbo.rubric_metric_value
                      WHERE rubric_version_id=?""", version_id, draft['sourceVersionId'])
    cursor.execute('SELECT id,area_key FROM dbo.rubric_area WHERE rubric_version_id=?', version_id)
    area_ids = {key: str(area_id) for area_id, key in cursor.fetchall()}
    if set(area_ids) != AREA_KEYS:
        raise HTTPException(503, 'No se pudieron copiar las cuatro áreas de la rúbrica.')
    cursor.execute("""DELETE FROM dbo.rubric_descriptor WHERE rubric_area_id IN
                      (SELECT id FROM dbo.rubric_area WHERE rubric_version_id=?)""", version_id)
    for area in validated.areas:
        area_id = area_ids[area.areaKey]
        cursor.execute('UPDATE dbo.rubric_area SET weight=? WHERE id=?', area.weight, area_id)
        for level, text in area.descriptors.model_dump().items():
            cursor.execute("""INSERT INTO dbo.rubric_descriptor(id,rubric_area_id,level,description)
                              VALUES(NEWID(),?,?,?)""", area_id, level, text)
    cursor.execute("""INSERT INTO dbo.rubric_publication
                      (id,source_version_id,actor_user_id,draft_id,draft_revision) VALUES(?,?,?,?,?)""",
                   version_id, draft['sourceVersionId'], actor_id, draft['id'], draft['revision'])
    cursor.execute('DELETE FROM dbo.rubric_edit_draft WHERE draft_slot=1')
    return {**_published(cursor, version_id), 'draft': None}
