"""Activated user directory and individual access control.

Invitations are not accounts. Eligibility follows the existing company readiness
rule: a stable Entra binding or an explicitly preserved legacy profile.
"""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict

import master_topics as store


Role = Literal['master_config', 'client_admin', 'spokesperson']
Order = Literal['name_asc', 'name_desc', 'created_desc', 'created_asc']
Status = Literal['active', 'suspended']
PAGE_SIZE = 10
ACTIVATED = """(EXISTS (SELECT 1 FROM dbo.entra_identity e WHERE e.user_id=u.id)
    OR EXISTS (SELECT 1 FROM dbo.legacy_access_profile l WHERE l.user_id=u.id))"""
ORDERS = {
    'name_asc': "COALESCE(NULLIF(u.display_name,''),u.email) COLLATE Latin1_General_100_CI_AI ASC,u.id ASC",
    'name_desc': "COALESCE(NULLIF(u.display_name,''),u.email) COLLATE Latin1_General_100_CI_AI DESC,u.id ASC",
    'created_desc': 'u.created_at DESC,u.id ASC',
    'created_asc': 'u.created_at ASC,u.id ASC',
}


def require_active_account(cursor, profile):
    # Always read SQL again, including requests carrying an unexpired JWT.
    if profile['role'] == 'master_config':
        return
    row = cursor.execute('SELECT account_status FROM dbo.app_user WHERE id=?', profile['id']).fetchone()
    if row is None or row[0] != 'active':
        raise HTTPException(403, 'Tu cuenta está suspendida o no está disponible. Contacta al configurador maestro.',
                            headers={'X-VoxReady-Access-Blocked': 'account'})


def _like(value):
    return '%' + value.replace('~', '~~').replace('%', '~%').replace('_', '~_').replace('[', '~[') + '%'


def list_users(cursor, *, client_id=None, query='', role=None, order='name_asc', page=1):
    where = f"""WHERE (u.is_deleted IS NULL OR u.is_deleted=0)
        AND u.role IN ('master_config','client_admin','spokesperson') AND {ACTIVATED}"""
    params = []
    if client_id is not None:
        where += " AND u.client_id=? AND u.role='spokesperson'"
        params.append(str(client_id))
    if role:
        where += ' AND u.role=?'
        params.append(role)
    if query.strip():
        where += """ AND (u.display_name COLLATE Latin1_General_100_CI_AI LIKE ? ESCAPE '~'
                     OR u.email COLLATE Latin1_General_100_CI_AI LIKE ? ESCAPE '~')"""
        params.extend([_like(query.strip())] * 2)
    total = int(cursor.execute('SELECT COUNT(*) FROM dbo.app_user u ' + where, *params).fetchone()[0])
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    cursor.execute(f"""SELECT u.id,u.display_name AS displayName,u.email,u.role,
        u.client_id AS clientId,c.name AS clientName,u.created_at AS createdAt,
        COALESCE(u.preferred_language,'es') AS preferredLanguage,u.account_status AS accountStatus,
        CASE WHEN u.role<>'master_config' AND (c.status='suspended' OR c.is_deleted=1)
            THEN 'suspended' ELSE 'active' END AS companyStatus
        FROM dbo.app_user u LEFT JOIN dbo.client c ON c.id=u.client_id
        {where} ORDER BY {ORDERS[order]} OFFSET ? ROWS FETCH NEXT ? ROWS ONLY""",
        *params, (page - 1) * PAGE_SIZE, PAGE_SIZE)
    items = store.rows(cursor)
    for item in items:
        item['id'] = str(item['id'])
        item['clientId'] = str(item['clientId']) if item['clientId'] else None
        item['status'] = 'suspended' if 'suspended' in (item['accountStatus'], item['companyStatus']) else 'active'
        if isinstance(item['createdAt'], datetime):
            item['createdAt'] = item['createdAt'].replace(tzinfo=timezone.utc).isoformat()
    return {'items': items, 'total': total, 'page': page, 'pageSize': PAGE_SIZE, 'totalPages': pages}


class AccountStatusRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Status


def set_status(cursor, user_id, status):
    row = cursor.execute(f"""SELECT u.role FROM dbo.app_user u WITH (UPDLOCK,HOLDLOCK)
        WHERE u.id=? AND (u.is_deleted IS NULL OR u.is_deleted=0) AND {ACTIVATED}""", str(user_id)).fetchone()
    if row is None:
        raise HTTPException(404, 'Cuenta activada no encontrada.')
    if row[0] not in ('client_admin', 'spokesperson'):
        raise HTTPException(403, 'El estado de los configuradores maestros no se puede modificar.')
    cursor.execute("""UPDATE dbo.app_user SET account_status=?,updated_at=SYSUTCDATETIME()
        WHERE id=? AND role IN ('client_admin','spokesperson') AND (is_deleted IS NULL OR is_deleted=0)""",
        status, str(user_id))
    if cursor.rowcount != 1:
        raise HTTPException(409, 'La cuenta cambió. Actualiza la lista.')
    return {'id': str(user_id), 'accountStatus': status}


def create_router(*, verify_token, database_factory):
    router = APIRouter()

    def no_store(response: Response):
        response.headers['Cache-Control'] = 'no-store'

    @router.get('/api/master/users', dependencies=[Depends(no_store)])
    def master_users(query: str = Query('', max_length=255), role: Role | None = None,
                     order: Order = 'name_asc', page: int = Query(1, ge=1), actor=Depends(verify_token)):
        with database_factory() as cursor:
            store.resolve_user(cursor, actor, master=True)
            return list_users(cursor, query=query, role=role, order=order, page=page)

    @router.get('/api/client/users', dependencies=[Depends(no_store)])
    def client_users(query: str = Query('', max_length=255), order: Order = 'name_asc',
                     page: int = Query(1, ge=1), actor=Depends(verify_token)):
        with database_factory() as cursor:
            profile = store.resolve_user(cursor, actor)
            if profile['role'] != 'client_admin':
                raise HTTPException(403, 'Se requiere el rol client_admin.')
            return list_users(cursor, client_id=profile['client_id'], query=query, order=order, page=page)

    @router.patch('/api/master/users/{user_id}/status', dependencies=[Depends(no_store)])
    def change_status(user_id: UUID, payload: AccountStatusRequest, actor=Depends(verify_token)):
        with database_factory() as cursor:
            store.resolve_user(cursor, actor, master=True)
            return set_status(cursor, user_id, payload.status)

    return router
