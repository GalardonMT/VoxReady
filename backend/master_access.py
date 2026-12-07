"""Invitaciones globales: solo un maestro puede autorizar nuevos maestros."""
import secrets
import uuid
from datetime import timezone
from typing import Annotated

import pyodbc
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints, field_validator

import entra_access
import master_topics as store
import pending_access as pending


class GlobalAccessAcknowledgement(BaseModel):
    model_config = ConfigDict(extra='forbid')
    acknowledgeGlobalAccess: StrictBool

    @field_validator('acknowledgeGlobalAccess')
    @classmethod
    def acknowledged(cls, value):
        if value is not True:
            raise ValueError('Debes confirmar el alcance global del acceso maestro.')
        return value


class MasterAccessRequest(GlobalAccessAcknowledgement):
    displayName: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]

    @field_validator('displayName')
    @classmethod
    def valid_name(cls, value):
        if len(value.encode('utf-16-le')) > 300:
            raise ValueError('El nombre supera el límite permitido.')
        return value


def enabled():
    return (entra_access.enabled('VOXREADY_MASTER_ACCESS_ENABLED')
            and entra_access.enabled('VOXREADY_PENDING_ACCESS_ENABLED'))


def schema_available(cursor):
    row = cursor.execute("SELECT COL_LENGTH('dbo.master_access','completed_user_id')").fetchone()
    return row is not None and row[0] is not None


def require_available(cursor):
    if not enabled() or not entra_access.client_admin_activation_ready() or not schema_available(cursor):
        raise HTTPException(503, 'La creación de maestros aún no está habilitada. Contacta al administrador de la plataforma.')


SELECT_ACCESS = """SELECT a.id,CAST(NULL AS uniqueidentifier) AS clientId,
    'master_config' AS role,a.display_name AS displayName,u.email,
    a.created_at AS createdAt,a.expires_at AS expiresAt,a.used_at AS usedAt,
    CAST(1 AS bit) AS accountChoice
    FROM dbo.master_access a LEFT JOIN dbo.app_user u ON u.id=a.completed_user_id"""


def list_users(cursor):
    cursor.execute("""SELECT id,display_name AS displayName,email
        FROM dbo.app_user WHERE role='master_config' AND (is_deleted IS NULL OR is_deleted=0)
        ORDER BY display_name,id""")
    masters = store.rows(cursor)
    for item in masters:
        item['id'] = str(item['id'])
    has_schema = schema_available(cursor)
    available = enabled() and entra_access.client_admin_activation_ready() and has_schema
    items = []
    if has_schema:
        cursor.execute(SELECT_ACCESS + ' ORDER BY a.created_at,a.id')
        items = [pending.serialize(item) for item in store.rows(cursor)]
    return {'masters': masters, 'items': items, 'creationAvailable': available,
            'activationAvailable': available}


def create_access(cursor, payload, actor_id):
    require_available(cursor)
    access_id = str(uuid.uuid4())
    cursor.execute("""INSERT INTO dbo.master_access(id,display_name,created_by)
        VALUES(?,?,?)""", access_id, payload.displayName, str(actor_id))
    cursor.execute(SELECT_ACCESS + ' WHERE a.id=?', access_id)
    return pending.serialize(store.rows(cursor)[0])


def issue_invitation(cursor, access_id):
    require_available(cursor)
    row = cursor.execute("""SELECT used_at FROM dbo.master_access WITH (UPDLOCK,HOLDLOCK)
        WHERE id=?""", str(access_id)).fetchone()
    if row is None:
        raise HTTPException(404, 'Invitación de maestro no encontrada.')
    if row[0] is not None:
        raise HTTPException(409, 'El acceso ya fue activado; no admite otro enlace.')
    token = secrets.token_urlsafe(32)
    cursor.execute("""UPDATE dbo.master_access SET token_hash=?,expires_at=DATEADD(hour,48,SYSUTCDATETIME()),
        generation=generation+1,updated_at=SYSUTCDATETIME() WHERE id=? AND used_at IS NULL""",
        pending.token_digest(token), str(access_id))
    if cursor.rowcount != 1:
        raise HTTPException(409, 'La invitación cambió. Actualiza la lista.')
    expires = cursor.execute('SELECT expires_at FROM dbo.master_access WHERE id=?', str(access_id)).fetchone()[0]
    return {'activationPath': '/activate/#' + token, 'expiresAt': expires.replace(tzinfo=timezone.utc), 'accountChoice': True}


def inspect_invitation(cursor, token):
    if not enabled() or not schema_available(cursor):
        raise HTTPException(404, 'El enlace no es válido o fue reemplazado.')
    row = cursor.execute("""SELECT expires_at,used_at,
        CASE WHEN expires_at<=SYSUTCDATETIME() THEN 1 ELSE 0 END
        FROM dbo.master_access WHERE token_hash=?""", pending.token_digest(token)).fetchone()
    if row is None:
        raise HTTPException(404, 'El enlace no es válido o fue reemplazado.')
    if row[1] is not None or row[2]:
        raise HTTPException(410, 'El enlace venció o ya fue utilizado. Solicita otro al maestro.')
    return {'role': 'master_config', 'expiresAt': row[0].replace(tzinfo=timezone.utc), 'accountChoice': True,
            'activationAvailable': entra_access.client_admin_activation_ready(),
            'message': 'Esta invitación concede administración global de VoxReady.'}


def complete_invitation(cursor, token, identity, *, acknowledge_global_access=False):
    require_available(cursor)
    email = entra_access.account_email(identity)
    pending.reserve_account_email(cursor)
    row = cursor.execute("""SELECT id,display_name,used_at,
        CASE WHEN expires_at<=SYSUTCDATETIME() THEN 1 ELSE 0 END
        FROM dbo.master_access WITH (UPDLOCK,HOLDLOCK) WHERE token_hash=?""",
        pending.token_digest(token)).fetchone()
    if row is None:
        raise HTTPException(404, 'El enlace no es válido o fue reemplazado.')
    if row[2] is not None or row[3]:
        raise HTTPException(410, 'El enlace venció o ya fue utilizado.')
    if acknowledge_global_access is not True:
        raise HTTPException(403, 'Debes confirmar que activarás un acceso maestro global. Actualiza la página y revisa la invitación.')
    if entra_access.mapped_profile(cursor, identity):
        raise HTTPException(409, 'Esta identidad ya tiene un perfil. No se cambiará su rol mediante una invitación.')
    cursor.execute("""SELECT TOP 1 id FROM dbo.app_user WITH (UPDLOCK,HOLDLOCK)
        WHERE id=? OR LOWER(LTRIM(RTRIM(email)))=LOWER(?)""", identity.object_id, email)
    if cursor.fetchone():
        raise HTTPException(409, 'La identidad o el correo ya pertenece a un perfil. No se cambiará su rol.')
    cursor.execute("""SELECT TOP 1 id FROM dbo.pending_access
        WHERE expected_email=? AND account_choice=0 AND used_at IS NULL""", email)
    if cursor.fetchone():
        raise HTTPException(409, 'El correo está reservado para otro acceso pendiente.')
    profile_id = str(uuid.uuid4())
    try:
        cursor.execute("""INSERT INTO dbo.app_user(id,client_id,email,display_name,role,preferred_language)
            VALUES(?,NULL,?,?,'master_config','es')""", profile_id, email, row[1])
        cursor.execute("""INSERT INTO dbo.entra_identity(tenant_id,object_id,user_id,issuer)
            VALUES(?,?,?,?)""", identity.tenant_id, identity.object_id, profile_id, identity.issuer)
    except pyodbc.IntegrityError as error:
        if any(code in str(error) for code in ('(2601)', '(2627)')):
            raise HTTPException(409, 'La identidad o el correo acaba de ocuparse. No se completó el acceso.') from None
        raise
    cursor.execute("""UPDATE dbo.master_access SET used_at=SYSUTCDATETIME(),completed_user_id=?,
        updated_at=SYSUTCDATETIME() WHERE id=? AND token_hash=? AND used_at IS NULL
        AND expires_at>SYSUTCDATETIME()""", profile_id, str(row[0]), pending.token_digest(token))
    if cursor.rowcount != 1:
        raise HTTPException(410, 'El enlace venció o cambió durante la activación.')
    return {'userId': profile_id, 'clientId': None, 'role': 'master_config'}


def create_router(*, require_master, database_factory, no_store):
    router = APIRouter(dependencies=[Depends(no_store)])

    @router.get('/api/master/users/masters')
    def list_masters(actor=Depends(require_master)):
        with database_factory() as cursor:
            return list_users(cursor)

    @router.post('/api/master/users/masters/pending-accesses', status_code=201)
    def create(payload: MasterAccessRequest, actor=Depends(require_master)):
        with database_factory() as cursor:
            return create_access(cursor, payload, actor['id'])

    @router.post('/api/master/users/masters/pending-accesses/{access_id}/invitation')
    def invitation(access_id: uuid.UUID, payload: GlobalAccessAcknowledgement, actor=Depends(require_master)):
        with database_factory() as cursor:
            return issue_invitation(cursor, access_id)

    return router
