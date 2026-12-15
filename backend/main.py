import asyncio
from contextlib import asynccontextmanager
import os
import json
import logging
import uuid
import re
import hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from pydantic import Field, StringConstraints, field_validator
from fastapi import FastAPI, HTTPException, Depends, Header, Query, Response, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from azure.storage.blob import BlobServiceClient, generate_blob_sas, BlobSasPermissions
from azure.servicebus import ServiceBusClient, ServiceBusMessage
import jwt
from jwt import PyJWKClient
import pyodbc
import master_topics as master_store
import progress_store
import schedule_store
import spokesperson_store
import microlessons as microlesson_store
import metrics_store
import rubric_store
from schemas.rubric import RubricDraftUpdate, RubricPublishRequest, RubricDiscardRequest
import client_store
import pending_access
import entra_access
import client_scenarios as client_scenario_store
import client_usage
import user_directory
import master_dashboard_store
import consent_store
import retention_store
import retention_job
import deletion_store
import baseline_store
import http_hardening
import sql_ids
from report_pdf import build_report_pdf
from schemas.master_dashboard import MasterDashboardResponse
from schemas.scenario import ScenarioDetailResponse, ScenarioPageResponse
from labeling_api import create_labeling_router, LabelingProblem

# Cargar variables de entorno locales si existen
try:
    from dotenv import load_dotenv
    load_dotenv(override=False)
    load_dotenv("../.env", override=False)
except ImportError:
    pass

logger = logging.getLogger("uvicorn.error")


def _retention_job_enabled() -> bool:
    return os.getenv("ENABLE_RETENTION_JOB", "false").strip().lower() in ("1", "true", "yes")


def _retention_job_interval_seconds() -> int:
    raw = os.getenv("RETENTION_JOB_INTERVAL_SECONDS", "86400")
    try:
        parsed = int(str(raw).strip())
    except ValueError:
        return 86400
    return max(300, parsed)


async def _retention_scheduler_loop(interval_seconds: int) -> None:
    """Periodic UK GDPR video retention sweep; uses SQL sp_getapplock across replicas."""
    try:
        # Breve espera inicial para no retrasar el arranque/healthcheck del contenedor.
        await asyncio.sleep(60)
        while True:
            try:
                if SQL_CONN_STR and STORAGE_CONN_STR:
                    result = await asyncio.to_thread(
                        retention_job.run_retention_sweep,
                        sql_connection_string=_normalize_sql_conn_str(SQL_CONN_STR),
                        storage_connection_string=STORAGE_CONN_STR,
                        container_name=CONTAINER_NAME,
                        dry_run=False,
                    )
                    logger.info(
                        "Retention job sweep finished: status=%s purged=%s evidence_purged=%s errors=%s",
                        result.get("status"),
                        result.get("sessionsPurged"),
                        result.get("labelingEvidencePurged"),
                        len(result.get("errors") or []),
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Aviso en ciclo programado de retention_job: %s", exc)
            await asyncio.sleep(interval_seconds)
    except asyncio.CancelledError:
        return


@asynccontextmanager
async def _app_lifespan(_app: FastAPI):
    scheduler_task = None
    if (
        _retention_job_enabled()
        and SQL_CONN_STR
        and STORAGE_CONN_STR
        and "PYTEST_CURRENT_TEST" not in os.environ
    ):
        interval = _retention_job_interval_seconds()
        logger.info("Programador automático de retención UK GDPR activado (intervalo=%ss).", interval)
        scheduler_task = asyncio.create_task(_retention_scheduler_loop(interval))
    try:
        yield
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            try:
                await scheduler_task
            except asyncio.CancelledError:
                pass


_docs_urls = http_hardening.resolve_api_docs_urls()
app = FastAPI(
    title="VoxReady Backend API",
    version="1.0.0",
    lifespan=_app_lifespan,
    **_docs_urls,
)


@app.exception_handler(consent_store.ConsentProblem)
def _consent_problem_handler(_request: Request, exc: consent_store.ConsentProblem):
    return JSONResponse(
        status_code=exc.status,
        content=exc.to_payload(),
        media_type="application/problem+json",
        headers={"Cache-Control": "no-store"},
    )


@app.exception_handler(retention_store.RetentionProblem)
def _retention_problem_handler(_request: Request, exc: retention_store.RetentionProblem):
    return JSONResponse(
        status_code=exc.status,
        content=exc.to_payload(),
        media_type="application/problem+json",
        headers={"Cache-Control": "no-store"},
    )


@app.exception_handler(deletion_store.DeletionProblem)
def _deletion_problem_handler(_request: Request, exc: deletion_store.DeletionProblem):
    return JSONResponse(
        status_code=exc.status,
        content=exc.to_payload(),
        media_type="application/problem+json",
        headers={"Cache-Control": "no-store"},
    )

# 1. Endurecimiento HTTP, Rate Limiting y CORS (HRD-1)
# Orden Starlette: último agregado = más externo (CORS envuelve 429/413 y cabeceras de seguridad).
app.add_middleware(http_hardening.BodySizeLimitMiddleware)
app.add_middleware(http_hardening.RateLimitMiddleware)
app.add_middleware(http_hardening.SecurityHeadersMiddleware)

_cors_origins, _cors_origin_regex = http_hardening.resolve_cors_config()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_origin_regex=_cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

# 2. Configuración desde variables de entorno
STORAGE_CONN_STR = os.getenv("STORAGE_CONNECTION_STRING", "")
CONTAINER_NAME = os.getenv("STORAGE_CONTAINER_NAME") or os.getenv("BLOB_CONTAINER_NAME", "recordings")
SERVICE_BUS_CONN_STR = os.getenv("SERVICE_BUS_CONNECTION_STRING", "")
QUEUE_NAME = os.getenv("SERVICE_BUS_QUEUE_NAME", "analysis-queue")
MICROLESSON_VIDEO_MAX_BYTES = int(os.getenv("MICROLESSON_VIDEO_MAX_BYTES", str(250 * 1024 * 1024)))
SQL_CONN_STR = os.getenv("SQL_CONNECTION_STRING") or os.getenv("DATABASE_URL", "")
JWKS_URL = os.getenv("JWKS_URL", "")
JWT_ISSUER = os.getenv("JWT_ISSUER", "")
JWT_AUDIENCE = os.getenv("JWT_AUDIENCE", "")
DEV_AUTH = os.getenv("DEV_AUTH", "false").lower() == "true"
LABELING_QUEUE_API_ENABLED = os.getenv("LABELING_QUEUE_API_ENABLED", "true").lower() == "true"
if DEV_AUTH and os.getenv("ENVIRONMENT", "production").lower() != "development":
    raise RuntimeError("DEV_AUTH solo se permite con ENVIRONMENT=development.")

# 3. Dependencia de validación de JWT (Microsoft Entra External ID)
_jwks_client: PyJWKClient | None = None

def _get_jwks_client() -> PyJWKClient | None:
    global _jwks_client
    if _jwks_client is None and JWKS_URL:
        _jwks_client = PyJWKClient(JWKS_URL, cache_keys=True)
    return _jwks_client

def _verify_identity_token(authorization: str = Header(None)):
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ")[1]

    # 1. El token de /dev/token conserva la identidad preasignada en app_user.
    if token and token.startswith("dev-user-") and DEV_AUTH:
        try:
            dev_user_id = str(uuid.UUID(token.removeprefix("dev-user-")))
        except (ValueError, AttributeError):
            raise HTTPException(status_code=401, detail="Token de desarrollo inválido") from None
        return {
            "sub": dev_user_id,
            "oid": dev_user_id,
            "name": "Dev User",
        }

    if (not token or token.startswith("dev-")) and DEV_AUTH:
        dev_email = os.getenv("DEV_AUTH_TEST_EMAIL", "").strip()
        if not dev_email:
            raise HTTPException(status_code=503, detail="DEV_AUTH_TEST_EMAIL no está configurado")
        return {
            "sub": "dev-user-001",
            "oid": "dev-user-001",
            "name": "Dev User",
            "email": dev_email,
        }

    if not token:
        raise HTTPException(status_code=401, detail="Token no provisto o inválido")

    # 2. Los tokens reales de Microsoft Entra siempre requieren firma válida:
    try:
        client = _get_jwks_client()
        if not client:
            raise HTTPException(status_code=401, detail="La validación de Microsoft Entra no está configurada.")
        signing_key = client.get_signing_key_from_jwt(token)
        allowed_audiences = [a for a in [
            JWT_AUDIENCE,
            "e219fd4b-3686-45dd-9656-b582d1fb0698",
            "5dd1bf8d-c0de-4f67-8131-df42e93dcf29",
            "api://5dd1bf8d-c0de-4f67-8131-df42e93dcf29"
        ] if a]
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=allowed_audiences if allowed_audiences else None,
            options={
                "verify_aud": bool(allowed_audiences),
                "verify_iss": False,
            },
        )
    except HTTPException:
        raise
    except Exception as error:
        logger.warning("Falló la validación firmada del token de Microsoft Entra: %s", type(error).__name__)
        raise HTTPException(status_code=401, detail="Token de Microsoft Entra inválido.") from None


def verify_token(authorization: str = Header(None)):
    """Cada solicitud protegida consulta permisos actuales, incluso con un JWT vigente.

    Los perfiles nuevos usan vínculos estables y validación estricta. Con el
    esquema habilitado, el fallback histórico solo alcanza el conjunto legado.
    """
    claims = _verify_identity_token(authorization)
    identity = None
    if entra_access.enabled('VOXREADY_ENTRA_IDENTITY_ENABLED'):
        try:
            identity = entra_access.verify(authorization)
        except HTTPException:
            # La compatibilidad solo alcanzará el conjunto legado, sin mapear
            # identidades ni permitir fallback hacia perfiles nuevos/vinculados.
            pass
    with master_store.database(SQL_CONN_STR) as cursor:
        if identity:
            profile_id = entra_access.mapped_profile(cursor, identity)
            if profile_id:
                claims = entra_access.BoundClaims(identity, profile_id)
        profile = master_store.resolve_user(cursor, claims, allow_unassigned_master=True)
        user_directory.require_active_account(cursor, profile)
        master_store.require_active_company(cursor, profile)
    return claims


user_directory_router = user_directory.create_router(
    verify_token=verify_token, database_factory=lambda: master_store.database(SQL_CONN_STR),
)
app.include_router(user_directory_router)
app.include_router(user_directory_router, prefix='/v1')


# 4. Esquemas de petición
class CreateSessionRequest(BaseModel):
    scenarioId: str | None = None
    scenario_id: str | None = None
    language: str = "es"
    tenant_id: str | None = "tenant-voxready-dev"

class ConsentRequest(BaseModel):
    acceptRecording: bool | None = None
    acknowledgeDeletion: bool | None = None
    policyVersion: str | None = None


class RecordingUrlRequest(BaseModel):
    contentType: str | None = None
    durationSeconds: int | None = Field(default=None, ge=0, le=14400)


ALLOWED_RECORDING_CONTENT_TYPES = {"video/webm", "video/mp4"}
RECORDING_MAX_SIZE_BYTES = 524_288_000

try:
    from schemas.session import (
        TurnInterval,
        FinishSessionRequest,
        WorkerTriggerPayload,
        BaselineAnalyzeRequest,
        WorkerBaselinePayload,
    )
    from schemas.schedule import ScheduleCreateRequest, ScheduleStartRequest, ScheduleUpdateRequest
    from services.worker_client import trigger_worker_analysis, trigger_worker_baseline_analysis
except (ImportError, ValueError):
    from backend.schemas.session import (
        TurnInterval,
        FinishSessionRequest,
        WorkerTriggerPayload,
        BaselineAnalyzeRequest,
        WorkerBaselinePayload,
    )
    from backend.schemas.schedule import ScheduleCreateRequest, ScheduleStartRequest, ScheduleUpdateRequest
    from backend.services.worker_client import trigger_worker_analysis, trigger_worker_baseline_analysis

# 5. Servicios de persistencia de usuarios (Azure SQL)
def _normalize_sql_conn_str(conn_str: str) -> str:
    """Normaliza la cadena de conexión para el driver ODBC Driver 18 en Azure SQL."""
    if "DRIVER=" not in conn_str.upper():
        conn_str = f"DRIVER={{ODBC Driver 18 for SQL Server}};{conn_str}"
    if "Encrypt=" not in conn_str and "ENCRYPT=" not in conn_str:
        conn_str += ";Encrypt=yes;TrustServerCertificate=no;Connection Timeout=15;"
    return conn_str

def _safe_uuid(val: str | None) -> str | None:
    if not val:
        return None
    try:
        return str(uuid.UUID(str(val)))
    except (ValueError, TypeError, AttributeError):
        return None

def sync_or_get_user(
    user_id: str,
    email: str,
    display_name: str,
    client_id: str | None,
    token_role: str | None
) -> dict:
    """Resuelve únicamente usuarios activos y preasignados en app_user."""
    if not SQL_CONN_STR:
        raise HTTPException(status_code=503, detail="Azure SQL no está configurado")

    user_uuid = _safe_uuid(user_id)
    clean_email = email.strip() if email else ""
    if not user_uuid and not clean_email:
        raise HTTPException(status_code=403, detail="Usuario no registrado en VoxReady")

    try:
        conn_str = _normalize_sql_conn_str(SQL_CONN_STR)
        with sql_ids.connect_sql(conn_str, timeout=10) as conn:
            cursor = conn.cursor()
            row = None
            if user_uuid:
                cursor.execute(
                    "SELECT id, client_id, email, display_name, role, preferred_language FROM dbo.app_user WHERE id = ? AND (is_deleted IS NULL OR is_deleted = 0)" + entra_access.legacy_filter(),
                    (user_uuid,)
                )
                row = cursor.fetchone()
            if not row and clean_email:
                cursor.execute(
                    "SELECT TOP 2 id, client_id, email, display_name, role, preferred_language FROM dbo.app_user WHERE LOWER(LTRIM(RTRIM(email))) = LOWER(?) AND (is_deleted IS NULL OR is_deleted = 0)" + entra_access.legacy_filter(),
                    (clean_email,)
                )
                matches = cursor.fetchall()
                if len(matches) == 1:
                    row = matches[0]
            if row is None:
                raise HTTPException(status_code=403, detail="Usuario no registrado en VoxReady")
            user_data = dict(zip((c[0].lower() for c in cursor.description), row))
            if clean_email and user_data.get("email") and user_data["email"].lower() != clean_email.lower():
                raise HTTPException(status_code=403, detail="La identidad no coincide con el usuario preasignado")
            if user_data.get("role") not in ("spokesperson", "client_admin", "master_config"):
                raise HTTPException(status_code=403, detail="El usuario no tiene un rol válido")
            if user_data["role"] != "master_config" and not user_data.get("client_id"):
                raise HTTPException(status_code=403, detail="El usuario no tiene una empresa asignada")
            return user_data
    except HTTPException:
        raise
    except pyodbc.Error:
        logger.exception("Azure SQL no disponible al resolver app_user")
        raise HTTPException(status_code=503, detail="No se pudo consultar el usuario en Azure SQL") from None

# 6. Endpoints
@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "backend-api"}


def require_local_access_diagnostics(request: Request):
    if (os.getenv('VOXREADY_LOCAL_ACCESS_DIAGNOSTICS_ENABLED') != 'true'
            or request.client is None or request.client.host not in ('127.0.0.1','::1')):
        raise HTTPException(404, 'No disponible.')


@app.get('/health/access-database', dependencies=[Depends(require_local_access_diagnostics)])
def access_database_probe(response: Response):
    """Solo la API local autorizada: huella de destino efectivo, sin nombres ni datos."""
    with master_store.database(SQL_CONN_STR) as cursor:
        row = cursor.execute("SELECT CONVERT(nvarchar(128),SERVERPROPERTY('ServerName')),DB_NAME(),COL_LENGTH('dbo.pending_access','account_choice')").fetchone()
    digest = hashlib.sha256(json.dumps([str(row[0]).lower(),str(row[1]).lower()]).encode()).hexdigest()
    response.headers['Cache-Control'] = 'no-store'
    return {'databaseFingerprint':digest,'accountChoiceSchemaAvailable':row[2] is not None}

@app.get("/me")
@app.get("/v1/me")
def get_current_user_profile(user: dict = Depends(verify_token)):
    """Obtiene el perfil preasignado; rol y empresa provienen de Azure SQL."""
    if isinstance(user, entra_access.BoundClaims):
        with master_store.database(SQL_CONN_STR) as cursor:
            cursor.execute('''SELECT id,client_id,email,display_name,role,preferred_language
                FROM dbo.app_user WHERE id=? AND is_deleted=0''', user.profile_id)
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(403, 'El perfil vinculado no está disponible.')
            return dict(zip(('userId', 'clientId', 'email', 'displayName', 'role', 'preferredLanguage'),
                            (str(row[0]), str(row[1]) if row[1] else None, *row[2:])))
    user_id = user.get("oid") or user.get("sub", "")
    email = (
        user.get("email")
        or user.get("preferred_username")
        or user.get("upn")
        or user.get("unique_name", "")
    )
    if not email and isinstance(user.get("emails"), list) and user["emails"]:
        email = user["emails"][0]
    display_name = (
        user.get("name")
        or (f"{user.get('given_name', '')} {user.get('family_name', '')}".strip())
        or (email.split("@")[0] if email else "Vocero")
    )
    db_user = sync_or_get_user(
        user_id=str(user_id),
        email=email or "",
        display_name=display_name,
        client_id=None,
        token_role=None,
    )

    return {
        "userId": str(db_user["id"]),
        "email": db_user.get("email") or email,
        "displayName": db_user.get("display_name") or display_name,
        "role": db_user["role"],
        "clientId": str(db_user["client_id"]) if db_user.get("client_id") else None,
        "preferredLanguage": db_user.get("preferred_language") or user.get("preferredLanguage", "es"),
    }


@app.get("/me/progress")
@app.get("/v1/me/progress")
def get_my_progress(lastN: int = 5, user: dict = Depends(verify_token)):
    return progress_store.get_progress(SQL_CONN_STR, user, lastN)


@app.get("/me/schedule")
@app.get("/v1/me/schedule")
def get_my_schedule(
    fromDate: date = Query(alias="fromDate"),
    toDate: date = Query(alias="toDate"),
    user: dict = Depends(verify_token),
):
    return schedule_store.list_calendar(SQL_CONN_STR, user, fromDate, toDate)


@app.post("/me/schedule", status_code=201)
@app.post("/v1/me/schedule", status_code=201)
def create_my_schedule(
    payload: ScheduleCreateRequest,
    user: dict = Depends(verify_token),
):
    return schedule_store.create_schedule(
        SQL_CONN_STR,
        user,
        payload.date,
        payload.scenario_id,
    )


@app.patch("/me/schedule/{schedule_id}")
@app.patch("/v1/me/schedule/{schedule_id}")
def update_my_schedule(
    schedule_id: str,
    payload: ScheduleUpdateRequest,
    user: dict = Depends(verify_token),
):
    return schedule_store.update_schedule(
        SQL_CONN_STR,
        user,
        schedule_id,
        scheduled_date=payload.date,
        scenario_id=payload.scenario_id,
    )


@app.post("/me/schedule/{schedule_id}/cancel")
@app.post("/v1/me/schedule/{schedule_id}/cancel")
def cancel_my_schedule(schedule_id: str, user: dict = Depends(verify_token)):
    return schedule_store.cancel_schedule(SQL_CONN_STR, user, schedule_id)


@app.post("/me/schedule/{schedule_id}/start", status_code=201)
@app.post("/v1/me/schedule/{schedule_id}/start", status_code=201)
def start_my_scheduled_practice(schedule_id: str, user: dict = Depends(verify_token), payload: ScheduleStartRequest | None = None):
    if payload is not None:
        return schedule_store.start_schedule(SQL_CONN_STR, user, schedule_id, expected_scenario_id=str(payload.scenario_id))
    return schedule_store.start_schedule(SQL_CONN_STR, user, schedule_id)


@app.get("/scenarios", response_model=ScenarioPageResponse)
@app.get("/v1/scenarios", response_model=ScenarioPageResponse)
def list_scenarios(response: Response, category: str = "", q: str = "", page: int = 1, pageSize: int = 20, user: dict = Depends(verify_token)):
    response.headers['Cache-Control'] = 'private, no-store'
    if page < 1 or pageSize < 1 or pageSize > 100:
        raise HTTPException(422, "Invalid pagination")
    return spokesperson_store.list_catalog(SQL_CONN_STR, user, category, q, page, pageSize)

@app.get("/scenarios/{scenario_id}", response_model=ScenarioDetailResponse)
@app.get("/v1/scenarios/{scenario_id}", response_model=ScenarioDetailResponse)
def get_scenario(scenario_id: str, response: Response, user: dict = Depends(verify_token)):
    response.headers['Cache-Control'] = 'private, no-store'
    return spokesperson_store.scenario_detail(SQL_CONN_STR, user, scenario_id)


@app.get(
    "/api/client/scenarios",
    response_model=client_scenario_store.ClientScenarioListResponse,
)
@app.get(
    "/v1/api/client/scenarios",
    response_model=client_scenario_store.ClientScenarioListResponse,
)
def list_client_scenarios(
    response: Response,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100),
    user: dict = Depends(verify_token),
):
    client_scenario_store.mark_private_no_store(response)
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        client_id = client_scenario_store.require_client_admin(profile)
        return client_scenario_store.list_available(cursor, client_id, page, pageSize)


@app.get(
    "/api/client/scenarios/{scenario_id}",
    response_model=client_scenario_store.ClientScenarioDetail,
)
@app.get(
    "/v1/api/client/scenarios/{scenario_id}",
    response_model=client_scenario_store.ClientScenarioDetail,
)
def get_client_scenario(
    scenario_id: uuid.UUID,
    response: Response,
    user: dict = Depends(verify_token),
):
    client_scenario_store.mark_private_no_store(response)
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        client_id = client_scenario_store.require_client_admin(profile)
        return client_scenario_store.get_available(cursor, client_id, scenario_id)

@app.post("/sessions", status_code=201)
@app.post("/v1/sessions", status_code=201)
@app.post("/api/sessions")
@app.post("/v1/api/sessions")
def create_session(payload: CreateSessionRequest, user: dict = Depends(verify_token), idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    scenario_id = payload.scenarioId or payload.scenario_id or "crisis-voceria-01"
    if SQL_CONN_STR:
        return spokesperson_store.create_session(SQL_CONN_STR, user, scenario_id, payload.language, idempotency_key)
    session_id = str(uuid.uuid4())
    return {
        "sessionId": session_id,
        "session_id": session_id,
        "scenarioId": scenario_id,
        "scenario_id": scenario_id,
        "status": "created",
        "questionCount": 8,
    }

@app.get("/sessions/my")
@app.get("/v1/sessions/my")
@app.get("/api/sessions/my")
@app.get("/v1/api/sessions/my")
def list_my_sessions(status: str = "completed", user: dict = Depends(verify_token)):
    """Obtiene el historial de sesiones del usuario actual (por defecto solo finalizadas con reporte)"""

    sessions_list = []

    if SQL_CONN_STR:
        try:
            conn_str = _normalize_sql_conn_str(SQL_CONN_STR)
            with sql_ids.connect_sql(conn_str, timeout=10) as conn:
                cur = conn.cursor()

                profile = master_store.resolve_user(cur, user, allow_unassigned_master=True)
                master_store.require_active_company(cur, profile)

                # Construir consulta flexible sobre sesiones completadas o con reporte asociado
                query = """
                    SELECT 
                        s.id,
                        s.scenario_id,
                        COALESCE(sc.title, 'Simulación de Vocería en Crisis') AS scenario_title,
                        s.created_at,
                        s.status,
                        COALESCE(r.overall_score, 0) AS overall_score,
                        CASE WHEN r.id IS NOT NULL THEN 1 ELSE 0 END AS has_report,
                        COALESCE(s.finished_at, r.generated_at, s.updated_at, s.created_at) AS practiced_at,
                        t.context AS scenario_description
                    FROM session s
                    LEFT JOIN scenario sc ON s.scenario_id = sc.id
                    LEFT JOIN topic t ON t.id = sc.topic_id
                    LEFT JOIN report r ON r.session_id = s.id AND r.is_current = 1
                    WHERE (s.is_deleted IS NULL OR s.is_deleted = 0)
                """
                params = []

                if status == "completed":
                    query += " AND (s.status = 'completed' OR r.id IS NOT NULL)"
                elif status:
                    query += " AND s.status = ?"
                    params.append(status)

                if profile['role'] == 'spokesperson':
                    query += " AND s.user_id = ? AND s.client_id = ?"
                    params.extend((profile['id'], profile['client_id']))
                elif profile['role'] == 'client_admin':
                    query += " AND s.client_id = ?"
                    params.append(profile['client_id'])

                query += " ORDER BY practiced_at DESC, s.created_at DESC, s.id DESC"

                cur.execute(query, params)
                rows = cur.fetchall()

                for row in rows:
                    created_val = row[3]
                    iso_date = (
                        created_val.isoformat()
                        if hasattr(created_val, "isoformat")
                        else str(created_val or datetime.now(timezone.utc).isoformat())
                    )
                    practiced_val = row[7]
                    if isinstance(practiced_val, datetime):
                        practiced_utc = (practiced_val.replace(tzinfo=timezone.utc)
                                         if practiced_val.tzinfo is None
                                         else practiced_val.astimezone(timezone.utc))
                        practiced_at = practiced_utc.isoformat().replace('+00:00', 'Z')
                    else:
                        practiced_at = iso_date
                    score_val = int(round(float(row[5] or 0)))
                    sessions_list.append({
                        "sessionId": sql_ids.canonical_identifier(row[0]),
                        "session_id": sql_ids.canonical_identifier(row[0]),
                        "scenarioId": sql_ids.canonical_identifier(row[1]) if row[1] else "crisis-voceria-01",
                        "scenario_id": sql_ids.canonical_identifier(row[1]) if row[1] else "crisis-voceria-01",
                        "scenarioTitle": str(row[2] or "Simulación de Vocería en Crisis"),
                        "scenario_title": str(row[2] or "Simulación de Vocería en Crisis"),
                        "scenarioDescription": str(row[8]).strip() if row[8] else None,
                        "createdAt": iso_date,
                        "created_at": iso_date,
                        "practicedAt": practiced_at,
                        "status": str(row[4] or "completed"),
                        "overallScore": score_val,
                        "overall_score": score_val,
                        "hasReport": bool(row[6] or row[4] == "completed"),
                    })
        except HTTPException:
            raise
        except pyodbc.Error:
            raise HTTPException(503, 'No se pudo consultar el historial de sesiones.') from None
    else:
        raise HTTPException(503, 'Azure SQL no está configurado.')

    return sessions_list

@app.get("/sessions/{session_id}")
@app.get("/v1/sessions/{session_id}")
@app.get("/api/sessions/{session_id}")
def get_session(session_id: str, user: dict = Depends(verify_token)):
    session_id = sql_ids.canonical_identifier(session_id)
    if SQL_CONN_STR:
        return spokesperson_store.get_session(SQL_CONN_STR, user, session_id)
    return {
        "sessionId": session_id,
        "scenarioId": "crisis-voceria-01",
        "status": "created",
        "difficulty": "intermediate",
        "followUpPolicy": {
            "difficulty": "intermediate",
            "enabled": True,
            "maxPerBaseQuestion": 1,
            "pressureLevel": "moderate",
        },
        "questions": [
            {"id": "q1", "sequenceNo": 1, "text": "¿Cuál es la gravedad real de la falla detectada en el lote de producción?"},
            {"id": "q2", "sequenceNo": 2, "text": "¿Cómo garantizan que otros productos en el mercado no estén afectados por el mismo problema?"},
            {"id": "q3", "sequenceNo": 3, "text": "¿Existe algún riesgo directo para la salud o integridad de los consumidores?"},
            {"id": "q4", "sequenceNo": 4, "text": "¿Qué compensación inmediata recibirán los clientes perjudicados?"},
            {"id": "q5", "sequenceNo": 5, "text": "¿Existen sanciones internas contra los responsables de la supervisión de calidad?"},
            {"id": "q6", "sequenceNo": 6, "text": "¿Cómo afectará este retiro las metas comerciales y financieras del trimestre?"},
            {"id": "q7", "sequenceNo": 7, "text": "¿Qué medidas concretas han implementado para que esto no vuelva a ocurrir jamás?"},
            {"id": "q8", "sequenceNo": 8, "text": "Para concluir, ¿cuál es el mensaje definitivo de la presidencia de la empresa a las familias?"}
        ],
        "retentionPolicy": {
            "version": "1.0",
            "keep": "full_recording",
            "termDays": 30
        }
    }

@app.post("/sessions/{session_id}/cancel")
@app.post("/v1/sessions/{session_id}/cancel")
@app.post("/api/sessions/{session_id}/cancel")
@app.post("/v1/api/sessions/{session_id}/cancel")
def cancel_session(session_id: str, user: dict = Depends(verify_token)):
    session_id = sql_ids.canonical_identifier(session_id)
    return spokesperson_store.cancel_session(SQL_CONN_STR, user, session_id)


@app.post("/sessions/{session_id}/consent")
@app.post("/v1/sessions/{session_id}/consent")
@app.post("/api/sessions/{session_id}/consent")
@app.post("/v1/api/sessions/{session_id}/consent")
def grant_consent(
    session_id: str,
    payload: ConsentRequest,
    request: Request,
    response: Response,
    user: dict = Depends(verify_token),
):
    session_id = sql_ids.canonical_identifier(session_id)
    response.headers["Cache-Control"] = "no-store"
    forwarded_for = (request.headers.get("x-forwarded-for") or "").split(",", 1)[0].strip()
    client_ip = forwarded_for or (request.client.host if request.client else None)
    user_agent = request.headers.get("user-agent")
    return consent_store.record_consent(
        SQL_CONN_STR,
        user,
        session_id,
        accept_recording=payload.acceptRecording,
        acknowledge_deletion=payload.acknowledgeDeletion,
        policy_version=payload.policyVersion,
        client_ip=client_ip,
        user_agent=user_agent,
    )

class DevTokenRequest(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=256)]

@app.post("/dev/token")
@app.post("/v1/dev/token")
def create_dev_token(payload: DevTokenRequest):
    if not DEV_AUTH:
        raise HTTPException(status_code=404, detail="Acceso de desarrollo no disponible.")
    with master_store.database(SQL_CONN_STR) as cursor:
        cursor.execute("""SELECT id FROM dbo.app_user
                          WHERE LOWER(LTRIM(RTRIM(email)))=LOWER(?)
                          AND (is_deleted IS NULL OR is_deleted=0)""", payload.email)
        matches = cursor.fetchall()
        if len(matches) != 1:
            raise HTTPException(status_code=404, detail="Usuario no registrado en VoxReady.")
        user_id = str(matches[0][0])
    return {
        "accessToken": f"dev-user-{user_id}",
        "tokenType": "Bearer",
        "expiresIn": 28800
    }

@app.put("/sessions/{session_id}/mock-upload")
@app.put("/v1/sessions/{session_id}/mock-upload")
def mock_upload(session_id: str, user: dict = Depends(verify_token)):
    session_id = sql_ids.canonical_identifier(session_id)
    if not DEV_AUTH or STORAGE_CONN_STR:
        raise HTTPException(status_code=404, detail="Ruta de carga simulada no disponible.")
    return {"status": "uploaded"}

@app.post("/sessions/{session_id}/recording-url")
@app.post("/v1/sessions/{session_id}/recording-url")
@app.post("/api/sessions/{session_id}/upload-url")
@app.post("/v1/api/sessions/{session_id}/upload-url")
def get_upload_sas_url(
    session_id: str,
    user: dict = Depends(verify_token),
    payload: RecordingUrlRequest | None = None,
):
    """Genera URL prefirmada temporal para subida directa desde el navegador (PUT)"""
    session_id = sql_ids.canonical_identifier(session_id)
    if payload and payload.contentType is not None:
        normalized_mime = payload.contentType.split(";", 1)[0].strip().lower()
        if normalized_mime not in ALLOWED_RECORDING_CONTENT_TYPES:
            raise consent_store.ConsentProblem(
                400,
                "invalid_content_type",
                f"Tipo MIME de grabación no soportado: {payload.contentType}",
            )
    access = spokesperson_store.require_session_access(SQL_CONN_STR, user, session_id)
    current_status = str(access.get('status') or '').lower()
    if current_status == 'created':
        raise consent_store.ConsentProblem(
            409,
            "consent_required",
            "No se puede grabar sin consentimiento biométrico previo.",
        )
    if current_status != 'consented':
        raise HTTPException(status_code=409, detail="La sesión ya no admite una nueva grabación.")
    consent_store.require_recorded_consent(SQL_CONN_STR, access['id'])
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    expires_iso = expires_at.isoformat(timespec="seconds").replace("+00:00", "Z")
    if not STORAGE_CONN_STR:
        mock_url = f"http://localhost:8000/v1/sessions/{session_id}/mock-upload"
        return {
            "upload_url": mock_url,
            "uploadUrl": mock_url,
            "blob_name": f"recordings/{session_id}.webm",
            "blobPath": f"recordings/{session_id}.webm",
            "expiresAt": expires_iso,
            "maxSizeBytes": RECORDING_MAX_SIZE_BYTES,
        }

    blob_name = f"recordings/{session_id}.webm"
    try:
        blob_service_client = BlobServiceClient.from_connection_string(STORAGE_CONN_STR)
        account_name = blob_service_client.account_name
        account_key = blob_service_client.credential.account_key

        sas_token = generate_blob_sas(
            account_name=account_name,
            container_name=CONTAINER_NAME,
            blob_name=blob_name,
            account_key=account_key,
            permission=BlobSasPermissions(create=True),
            expiry=expires_at
        )
        upload_url = f"https://{account_name}.blob.core.windows.net/{CONTAINER_NAME}/{blob_name}?{sas_token}"
        return {
            "upload_url": upload_url,
            "uploadUrl": upload_url,
            "blob_name": blob_name,
            "blobPath": blob_name,
            "expiresAt": expires_iso,
            "maxSizeBytes": RECORDING_MAX_SIZE_BYTES,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generando SAS token: {str(e)}")


@app.put("/sessions/{session_id}/baseline/mock-upload")
@app.put("/v1/sessions/{session_id}/baseline/mock-upload")
def mock_baseline_upload(session_id: str, user: dict = Depends(verify_token)):
    session_id = sql_ids.canonical_identifier(session_id)
    if not DEV_AUTH or STORAGE_CONN_STR:
        raise HTTPException(status_code=404, detail="Ruta de carga basal simulada no disponible.")
    return {"status": "uploaded", "sessionId": session_id}


@app.post("/sessions/{session_id}/baseline/upload-url")
@app.post("/v1/sessions/{session_id}/baseline/upload-url")
@app.post("/api/sessions/{session_id}/baseline/upload-url")
@app.post("/v1/api/sessions/{session_id}/baseline/upload-url")
def get_baseline_upload_sas_url(
    session_id: str,
    user: dict = Depends(verify_token),
    payload: RecordingUrlRequest | None = None,
):
    """Genera URL temporal SAS (TTL 10 min) para subir el clip efímero de calibración corporal."""
    session_id = sql_ids.canonical_identifier(session_id)
    if payload and payload.contentType is not None:
        normalized_mime = payload.contentType.split(";", 1)[0].strip().lower()
        if normalized_mime not in ALLOWED_RECORDING_CONTENT_TYPES:
            raise consent_store.ConsentProblem(
                400,
                "invalid_content_type",
                f"Tipo MIME de calibración no soportado: {payload.contentType}",
            )
    access = spokesperson_store.require_session_access(SQL_CONN_STR, user, session_id)
    current_status = str(access.get("status") or "").lower()
    if current_status == "created":
        raise consent_store.ConsentProblem(
            409,
            "consent_required",
            "No se puede calibrar la postura sin consentimiento biométrico previo.",
        )
    if current_status != "consented":
        raise HTTPException(status_code=409, detail="La sesión ya no admite calibración corporal.")
    consent_store.require_recorded_consent(SQL_CONN_STR, access["id"])

    session_uuid = sql_ids.canonical_identifier(access["id"])
    blob_name = baseline_store.baseline_blob_path(session_uuid)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
    expires_iso = expires_at.isoformat(timespec="seconds").replace("+00:00", "Z")

    if not STORAGE_CONN_STR:
        mock_url = f"http://localhost:8000/v1/sessions/{session_uuid}/baseline/mock-upload"
        return {
            "upload_url": mock_url,
            "uploadUrl": mock_url,
            "blob_name": blob_name,
            "blobPath": blob_name,
            "expiresAt": expires_iso,
            "maxSizeBytes": baseline_store.BASELINE_MAX_SIZE_BYTES,
        }

    try:
        blob_service_client = BlobServiceClient.from_connection_string(STORAGE_CONN_STR)
        account_name = blob_service_client.account_name
        account_key = blob_service_client.credential.account_key

        sas_token = generate_blob_sas(
            account_name=account_name,
            container_name=CONTAINER_NAME,
            blob_name=blob_name,
            account_key=account_key,
            permission=BlobSasPermissions(create=True, write=True),
            expiry=expires_at,
        )
        upload_url = f"https://{account_name}.blob.core.windows.net/{CONTAINER_NAME}/{blob_name}?{sas_token}"
        return {
            "upload_url": upload_url,
            "uploadUrl": upload_url,
            "blob_name": blob_name,
            "blobPath": blob_name,
            "expiresAt": expires_iso,
            "maxSizeBytes": baseline_store.BASELINE_MAX_SIZE_BYTES,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error generando SAS de calibración: {str(exc)}")


@app.post("/sessions/{session_id}/baseline/analyze")
@app.post("/v1/sessions/{session_id}/baseline/analyze")
@app.post("/api/sessions/{session_id}/baseline/analyze")
@app.post("/v1/api/sessions/{session_id}/baseline/analyze")
async def analyze_session_baseline(
    session_id: str,
    payload: BaselineAnalyzeRequest,
    user: dict = Depends(verify_token),
):
    """
    Dispara el pre-análisis de línea base corporal en ca-analysis-worker con espera híbrida acotada.
    El video temporal se elimina en el worker inmediatamente tras extraer las métricas numéricas.
    """
    session_id = sql_ids.canonical_identifier(session_id)
    access = spokesperson_store.require_session_access(SQL_CONN_STR, user, session_id)
    current_status = str(access.get("status") or "").lower()
    if current_status == "created":
        raise consent_store.ConsentProblem(
            409,
            "consent_required",
            "No se puede analizar la calibración sin consentimiento biométrico previo.",
        )
    if current_status != "consented":
        raise HTTPException(status_code=409, detail="La sesión ya no admite calibración corporal.")
    consent_store.require_recorded_consent(SQL_CONN_STR, access["id"])

    session_uuid = sql_ids.canonical_identifier(access["id"])
    client_id = sql_ids.canonical_identifier(access["profile"]["client_id"])
    expected_blob_path = baseline_store.baseline_blob_path(session_uuid)

    if payload.blobPath and payload.blobPath.strip() != expected_blob_path:
        raise HTTPException(status_code=422, detail="La ruta del clip de calibración no corresponde a la sesión.")

    # Si el vocero excluyó las 4 zonas manualmente, equivale a omitir la calibración sin llamar al worker
    user_excluded = list(payload.excludedZones or [])
    if set(user_excluded) >= {"head", "shoulders", "torso", "hands"}:
        saved_skip = baseline_store.upsert_session_baseline(
            SQL_CONN_STR,
            session_uuid=session_uuid,
            client_id=client_id,
            status="skipped",
            quality_status=None,
            duration_sec=payload.durationSeconds,
            visible_zones=[],
            excluded_zones=user_excluded,
            baseline_metrics=None,
            error_message=None,
        )
        return JSONResponse(
            status_code=200,
            content={
                **saved_skip,
                "fallbackToAsync": False,
                "canRetry": True,
                "canContinueWithoutBaseline": True,
                "message": "Todas las zonas corporales fueron excluidas; se aplicará la evaluación estándar.",
            },
        )

    # Registrar estado pendiente antes de contactar al worker
    baseline_store.upsert_session_baseline(
        SQL_CONN_STR,
        session_uuid=session_uuid,
        client_id=client_id,
        status="pending",
        duration_sec=payload.durationSeconds,
        excluded_zones=user_excluded,
    )

    worker_payload = WorkerBaselinePayload(
        sessionId=session_uuid,
        clientId=client_id,
        blobPath=expected_blob_path,
        staticPhaseSeconds=payload.staticPhaseSeconds,
        speakingPhaseSeconds=payload.speakingPhaseSeconds,
        excludedZones=user_excluded,
    )
    worker_res = await trigger_worker_baseline_analysis(
        worker_payload,
        wait_timeout_seconds=payload.waitTimeoutSeconds,
    )
    outcome = worker_res.get("outcome")

    if outcome == "completed":
        data = worker_res.get("data") or {}
        worker_status = str(data.get("status") or "failed").strip().lower()
        merged_excluded = list(dict.fromkeys([*(data.get("excludedZones") or []), *user_excluded]))
        filtered_visible = [z for z in (data.get("visibleZones") or []) if z not in set(merged_excluded)]
        if worker_status == "ready":
            saved = baseline_store.upsert_session_baseline(
                SQL_CONN_STR,
                session_uuid=session_uuid,
                client_id=client_id,
                status="ready",
                quality_status=data.get("qualityStatus") or "good",
                duration_sec=data.get("durationSeconds", payload.durationSeconds),
                frames_analyzed=data.get("framesAnalyzed"),
                visible_zones=filtered_visible,
                excluded_zones=merged_excluded,
                baseline_metrics=data.get("baselineMetrics"),
                error_message=None,
            )
            return JSONResponse(
                status_code=200,
                content={
                    **saved,
                    "fallbackToAsync": False,
                    "canRetry": True,
                    "canContinueWithoutBaseline": True,
                    "message": data.get("message") or "Tu referencia corporal está registrada.",
                },
            )

        error_msg = data.get("errorMessage") or "No se pudo observar con suficiente claridad tu postura."
        saved_failed = baseline_store.upsert_session_baseline(
            SQL_CONN_STR,
            session_uuid=session_uuid,
            client_id=client_id,
            status="failed",
            quality_status=data.get("qualityStatus") or "poor",
            duration_sec=data.get("durationSeconds", payload.durationSeconds),
            frames_analyzed=data.get("framesAnalyzed"),
            visible_zones=data.get("visibleZones") or [],
            excluded_zones=data.get("excludedZones") or ["head", "shoulders", "torso", "hands"],
            baseline_metrics=None,
            error_message=error_msg,
        )
        return JSONResponse(
            status_code=200,
            content={
                **saved_failed,
                "fallbackToAsync": False,
                "canRetry": True,
                "canContinueWithoutBaseline": True,
                "message": error_msg,
            },
        )

    if outcome in ("pending", "timeout"):
        return JSONResponse(
            status_code=202,
            content={
                "sessionId": session_uuid,
                "status": "pending",
                "qualityStatus": None,
                "visibleZones": [],
                "excludedZones": [],
                "fallbackToAsync": True,
                "canRetry": False,
                "canContinueWithoutBaseline": True,
                "message": "Tu referencia corporal sigue procesándose en segundo plano. Puedes comenzar la entrevista ahora.",
            },
        )

    fallback_msg = "No fue posible completar la calibración en este momento; puedes reintentar o continuar sin ella."
    saved_err = baseline_store.upsert_session_baseline(
        SQL_CONN_STR,
        session_uuid=session_uuid,
        client_id=client_id,
        status="failed",
        quality_status="poor",
        duration_sec=payload.durationSeconds,
        visible_zones=[],
        excluded_zones=["head", "shoulders", "torso", "hands"],
        error_message=worker_res.get("error") or fallback_msg,
    )
    return JSONResponse(
        status_code=200,
        content={
            **saved_err,
            "fallbackToAsync": False,
            "canRetry": True,
            "canContinueWithoutBaseline": True,
            "message": fallback_msg,
        },
    )


@app.post("/sessions/{session_id}/baseline/skip")
@app.post("/v1/sessions/{session_id}/baseline/skip")
@app.post("/api/sessions/{session_id}/baseline/skip")
@app.post("/v1/api/sessions/{session_id}/baseline/skip")
def skip_session_baseline(session_id: str, user: dict = Depends(verify_token)):
    """Permite al vocero omitir la calibración corporal por comodidad o accesibilidad (Regla VISUM)."""
    session_id = sql_ids.canonical_identifier(session_id)
    access = spokesperson_store.require_session_access(SQL_CONN_STR, user, session_id)
    current_status = str(access.get("status") or "").lower()
    if current_status not in ("created", "consented"):
        raise HTTPException(status_code=409, detail="La sesión ya no admite cambios de calibración.")
    session_uuid = sql_ids.canonical_identifier(access["id"])
    client_id = sql_ids.canonical_identifier(access["profile"]["client_id"])
    saved = baseline_store.upsert_session_baseline(
        SQL_CONN_STR,
        session_uuid=session_uuid,
        client_id=client_id,
        status="skipped",
        quality_status=None,
        visible_zones=[],
        excluded_zones=[],
        baseline_metrics=None,
        error_message=None,
    )
    return {
        "sessionId": saved["sessionId"],
        "status": "skipped",
        "message": "Calibración corporal omitida para esta sesión. Se aplicará la evaluación estándar.",
    }


@app.get("/sessions/{session_id}/baseline")
@app.get("/v1/sessions/{session_id}/baseline")
@app.get("/api/sessions/{session_id}/baseline")
@app.get("/v1/api/sessions/{session_id}/baseline")
def get_session_baseline(session_id: str, user: dict = Depends(verify_token)):
    """Consulta el estado actual de la línea base corporal registrada para una sesión."""
    session_id = sql_ids.canonical_identifier(session_id)
    access = spokesperson_store.require_session_access(SQL_CONN_STR, user, session_id, read_only=True)
    session_uuid = sql_ids.canonical_identifier(access["id"])
    client_id = sql_ids.canonical_identifier(access["profile"]["client_id"])
    record = baseline_store.get_session_baseline(SQL_CONN_STR, session_uuid, client_id)
    if not record:
        return {
            "sessionId": session_uuid,
            "status": "none",
            "qualityStatus": None,
            "visibleZones": [],
            "excludedZones": [],
            "baselineMetrics": None,
        }
    return record

def _evaluate_session_recording_retention(session_uuid: str) -> dict:
    if not SQL_CONN_STR:
        return {
            "allowed": True,
            "reason": "available",
            "expiresAt": None,
            "effectivePolicy": {
                "version": retention_store.DEFAULT_POLICY_VERSION,
                "keep": retention_store.DEFAULT_RETENTION_KEEP,
                "termDays": retention_store.DEFAULT_RETENTION_TERM_DAYS,
            },
        }
    with master_store.database(SQL_CONN_STR) as cursor:
        return retention_store.evaluate_recording_access(cursor, session_uuid)


def _recording_unavailable_detail(reason: str) -> str:
    if reason == "metrics_only":
        return "La política de retención vigente solo conserva métricas y transcripción; la grabación de video no está disponible."
    if reason == "expired":
        return "La grabación expiró conforme al plazo de retención vigente y ya no está disponible."
    if reason == "deleted":
        return "La grabación ya no existe en el almacenamiento."
    return "La grabación no está disponible."


def _candidate_playback_blob_names(
    session_id: str,
    *,
    external_session_id: str | None = None,
) -> list[str]:
    candidates: list[str] = []
    for raw in (external_session_id, session_id):
        cleaned = sql_ids.canonical_identifier(raw)
        if not cleaned:
            continue
        blob_name = f"recordings/{cleaned}.webm"
        if blob_name not in candidates:
            candidates.append(blob_name)
    return candidates


def _resolve_existing_playback_blob(
    container_client,
    session_id: str,
    *,
    external_session_id: str | None = None,
) -> str | None:
    for candidate in _candidate_playback_blob_names(
        session_id,
        external_session_id=external_session_id,
    ):
        if container_client.get_blob_client(candidate).exists():
            return candidate
    return None


@app.get("/sessions/{session_id}/recording-url")
@app.get("/v1/sessions/{session_id}/recording-url")
@app.get("/api/sessions/{session_id}/recording-url")
@app.get("/v1/api/sessions/{session_id}/recording-url")
def get_playback_sas_url(
    session_id: str,
    user: dict = Depends(verify_token),
    response: Response = None,
):
    """Genera URL prefirmada temporal de LECTURA para reproducir la grabación desde el navegador"""
    session_id = sql_ids.canonical_identifier(session_id)
    if response is not None:
        response.headers["Cache-Control"] = "no-store"
    access = spokesperson_store.require_session_access(SQL_CONN_STR, user, session_id, read_only=True)
    retention_eval = _evaluate_session_recording_retention(access["id"])
    if not retention_eval["allowed"]:
        reason = retention_eval["reason"]
        raise retention_store.RetentionProblem(
            410,
            "recording_unavailable",
            _recording_unavailable_detail(reason),
            extra={
                "reason": reason,
                "expiresAt": retention_eval["expiresAt"],
                "retentionPolicy": retention_eval["effectivePolicy"],
            },
        )

    blob_name = f"recordings/{session_id}.webm"

    if not STORAGE_CONN_STR:
        return {
            "playback_url": "",
            "playbackUrl": None,
            "recordingAvailable": False,
            "recordingUnavailableReason": "storage_unconfigured",
            "expiresAt": retention_eval["expiresAt"],
            "session_id": session_id,
            "message": "Storage no configurado en desarrollo local",
        }

    try:
        blob_service_client = BlobServiceClient.from_connection_string(STORAGE_CONN_STR)
        container_client = blob_service_client.get_container_client(CONTAINER_NAME)
        resolved_blob_name = _resolve_existing_playback_blob(
            container_client,
            session_id,
            external_session_id=access.get("external_session_id"),
        )

        if not resolved_blob_name:
            raise retention_store.RetentionProblem(
                410,
                "recording_unavailable",
                _recording_unavailable_detail("deleted"),
                extra={
                    "reason": "deleted",
                    "expiresAt": retention_eval["expiresAt"],
                    "retentionPolicy": retention_eval["effectivePolicy"],
                },
            )

        account_name = blob_service_client.account_name
        account_key = blob_service_client.credential.account_key

        sas_token = generate_blob_sas(
            account_name=account_name,
            container_name=CONTAINER_NAME,
            blob_name=resolved_blob_name,
            account_key=account_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.now(timezone.utc) + timedelta(minutes=60),
        )
        playback_url = f"https://{account_name}.blob.core.windows.net/{CONTAINER_NAME}/{resolved_blob_name}?{sas_token}"
        return {
            "playback_url": playback_url,
            "playbackUrl": playback_url,
            "recordingAvailable": True,
            "expiresAt": retention_eval["expiresAt"],
            "session_id": session_id,
        }
    except (HTTPException, retention_store.RetentionProblem):
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generando URL de reproducción: {str(e)}")


@app.post("/sessions/{session_id}/finish", status_code=202)
@app.post("/v1/sessions/{session_id}/finish", status_code=202)
@app.post("/api/sessions/{session_id}/finish", status_code=202)
@app.post("/v1/api/sessions/{session_id}/finish", status_code=202)
async def finish_session(session_id: str, payload: FinishSessionRequest, user: dict = Depends(verify_token)):
    """
    Finaliza la grabación de la sesión, registra el job de análisis en Azure SQL
    y dispara la inferencia asíncrona en ca-analysis-worker vía HTTP interno (escalado 0 a 1).
    """
    session_id = sql_ids.canonical_identifier(session_id)
    access = spokesperson_store.require_session_access(SQL_CONN_STR, user, session_id)
    session_uuid = sql_ids.canonical_identifier(access['id'])
    job_id = str(uuid.uuid4())
    rubric_version_id = None
    blob_path = f"recordings/{session_id}.webm"
    if any(path and path != blob_path for path in (payload.blobPath, payload.video_blob_name)):
        raise HTTPException(422, "La ruta de grabación no corresponde a la sesión.")

    # 1. Gestionar estado y job en Azure SQL si está configurado
    if SQL_CONN_STR:
        try:
            conn_str = _normalize_sql_conn_str(SQL_CONN_STR)
            with sql_ids.connect_sql(conn_str, timeout=10) as conn:
                cur = conn.cursor()
                cur.execute("""SELECT id, status, rubric_version_id FROM session WITH (UPDLOCK,HOLDLOCK)
                               WHERE id=? AND user_id=? AND client_id=? AND is_deleted=0""",
                            session_uuid, access['profile']['id'], access['profile']['client_id'])
                session_row = cur.fetchone()
                if session_row is None:
                    raise HTTPException(404, "Sesión no encontrada.")
                rubric_version_id = session_row[2]
                current_status = str(session_row[1]).lower()
                cur.execute("""SELECT TOP 1 id FROM analysis_job
                                WHERE session_id=? AND status IN ('running','processing')
                                ORDER BY created_at DESC,id DESC""", session_uuid)
                existing_job = cur.fetchone()
                if current_status in ('analyzing', 'processing'):
                    if not existing_job:
                        raise HTTPException(status_code=409, detail="La sesión está en análisis sin un trabajo activo recuperable.")
                    conn.rollback()
                    return {
                        "sessionId": session_id,
                        "session_id": session_id,
                        "status": "analyzing",
                        "analysisId": str(existing_job[0]),
                        "estimatedSeconds": 45,
                    }
                if current_status == 'created':
                    raise consent_store.ConsentProblem(
                        409,
                        "consent_required",
                        "No se puede finalizar la sesión sin consentimiento biométrico previo.",
                    )
                if current_status != 'consented':
                    raise HTTPException(status_code=409, detail="La sesión no se puede finalizar en su estado actual.")
                if not consent_store.has_recorded_consent(cur, session_uuid):
                    raise consent_store.ConsentProblem(
                        409,
                        "consent_required",
                        "No se encontró un registro de consentimiento biométrico válido para esta sesión.",
                    )

                # Crear registro en analysis_job
                cur.execute("""
                    INSERT INTO analysis_job (id, session_id, rubric_version_id, status, started_at, created_at, updated_at)
                    VALUES (?, ?, ?, 'running', SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME())
                """, (job_id, session_uuid, rubric_version_id))

                # Transicionar sesión a 'analyzing'
                cur.execute("""
                    UPDATE session 
                    SET status = 'analyzing', finished_at = SYSUTCDATETIME(), updated_at = SYSUTCDATETIME()
                    WHERE id = ? AND user_id = ? AND client_id = ? AND is_deleted = 0
                """, session_uuid, access['profile']['id'], access['profile']['client_id'])

                # Sincronizar registro de turnos en session_question (sin redundancia de texto)
                if payload.turns:
                    for turn in payload.turns:
                        valid_q = _safe_uuid(turn.questionId)
                        if valid_q:
                            cur.execute("SELECT id FROM question WHERE id = ?", valid_q)
                            if not cur.fetchone():
                                valid_q = None
                        if not valid_q:
                            cur.execute("""
                                SELECT sq.question_id 
                                FROM scenario_question sq
                                JOIN session s ON s.scenario_id = sq.scenario_id
                                WHERE s.id = ? AND sq.sequence_no = ?
                            """, (session_uuid, turn.sequenceNo))
                            row_sq = cur.fetchone()
                            if row_sq:
                                valid_q = str(row_sq[0])
                        if not valid_q:
                            cur.execute("SELECT TOP 1 id FROM question")
                            row_any = cur.fetchone()
                            valid_q = str(row_any[0]) if row_any else None

                        cur.execute(
                            "SELECT id FROM session_question WHERE session_id = ? AND (question_id = ? OR sequence_no = ?)",
                            (session_uuid, valid_q or "", turn.sequenceNo)
                        )
                        if not cur.fetchone() and valid_q:
                            cur.execute("""
                                INSERT INTO session_question (
                                    id, session_id, question_id, sequence_no, asked_at, created_at, updated_at
                                )
                                VALUES (NEWID(), ?, ?, ?, SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME())
                            """, (session_uuid, valid_q, turn.sequenceNo))

                conn.commit()
                logger.info(f"Sesión {session_uuid} actualizada a 'analyzing' (Job: {job_id}, Turnos: {len(payload.turns or [])}) en Azure SQL.")
        except (HTTPException, consent_store.ConsentProblem):
            raise
        except Exception as e_sql:
            logger.error("No se pudo preparar el análisis de forma transaccional: %s", type(e_sql).__name__)
            raise HTTPException(
                status_code=503,
                detail="No se pudo preparar el análisis de forma transaccional.",
            ) from None

    # Normalizar turnos (turns o question_marks)
    turns = list(payload.turns or [])
    if not turns and payload.question_marks:
        for idx, qm in enumerate(payload.question_marks):
            q_idx = qm.get("questionIndex", idx)
            start_ms = qm.get("startMs", 0)
            end_ms = qm.get("endMs")
            if end_ms is None:
                end_ms = start_ms + 5000
            turns.append(TurnInterval(
                questionId=f"q-{q_idx + 1}",
                sequenceNo=idx + 1,
                startMs=int(start_ms),
                endMs=int(end_ms)
            ))

    # 2. Despachar llamada HTTP interna al worker (DNS privado de Container Apps)
    trigger_payload = WorkerTriggerPayload(
        sessionId=session_id,
        jobId=job_id,
        rubricVersionId=str(rubric_version_id) if rubric_version_id else "",
        blobPath=blob_path,
        turns=turns
    )

    worker_started = await trigger_worker_analysis(trigger_payload)
    if not worker_started:
        logger.warning(f"No se pudo confirmar el inicio del worker HTTP para job {job_id}.")
        # Fallback de seguridad: si Service Bus está configurado, encolar como contingencia
        if SERVICE_BUS_CONN_STR:
            try:
                message_payload = {
                    "event_type": "SESSION_RECORDING_COMPLETED",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "payload": {
                        "session_id": session_id,
                        "job_id": job_id,
                        "rubric_version_id": str(rubric_version_id) if rubric_version_id else None,
                        "user_id": access['profile']['id'],
                        "scenario_id": access['scenario_id'],
                        "tenant_id": access['profile']['client_id'],
                        "media": {
                            "video_blob_name": blob_path,
                            "storage_container": CONTAINER_NAME
                        },
                        "turns": [t.model_dump() for t in turns]
                    }
                }
                with ServiceBusClient.from_connection_string(SERVICE_BUS_CONN_STR) as sb_client:
                    with sb_client.get_queue_sender(queue_name=QUEUE_NAME) as sender:
                        msg = ServiceBusMessage(json.dumps(message_payload), content_type="application/json")
                        sender.send_messages(msg)
                logger.info(f"Mensaje de contingencia encolado en Service Bus para sesión {session_id}")
            except Exception as sb_err:
                logger.warning(f"Fallo en encolado de contingencia Service Bus: {sb_err}")

    return {
        "sessionId": session_id,
        "session_id": session_id,
        "status": "analyzing",
        "analysisId": job_id,
        "estimatedSeconds": 45
    }


def _generate_playback_sas_url(
    session_id: str,
    duration_minutes: int = 60,
    *,
    check_exists: bool = True,
    external_session_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Genera URL temporal SAS de lectura para la grabación; nunca retorna una URL pública fija."""
    if not STORAGE_CONN_STR:
        return None, "storage_unconfigured"
    session_id = sql_ids.canonical_identifier(session_id)
    external_session_id = sql_ids.canonical_optional_identifier(external_session_id)
    try:
        blob_service_client = BlobServiceClient.from_connection_string(STORAGE_CONN_STR)
        blob_name = f"recordings/{external_session_id or session_id}.webm"
        if check_exists:
            container_client = blob_service_client.get_container_client(CONTAINER_NAME)
            resolved_blob_name = _resolve_existing_playback_blob(
                container_client,
                session_id,
                external_session_id=external_session_id,
            )
            if not resolved_blob_name:
                return None, "deleted"
            blob_name = resolved_blob_name
        account_name = blob_service_client.account_name
        account_key = blob_service_client.credential.account_key
        sas_token = generate_blob_sas(
            account_name=account_name,
            container_name=CONTAINER_NAME,
            blob_name=blob_name,
            account_key=account_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.now(timezone.utc) + timedelta(minutes=duration_minutes),
        )
        return (
            f"https://{account_name}.blob.core.windows.net/{CONTAINER_NAME}/{blob_name}?{sas_token}",
            None,
        )
    except Exception as e:
        logger.warning(f"Aviso al generar SAS URL de lectura para {session_id}: {e}")
        return None, "storage_unconfigured"


def _load_session_rubric_snapshot(session_uuid: str) -> dict | None:
    """Lee pesos de área y umbrales de la versión de rúbrica exacta usada en la sesión."""
    if not SQL_CONN_STR or not session_uuid:
        return None
    try:
        conn_str = _normalize_sql_conn_str(SQL_CONN_STR)
        with sql_ids.connect_sql(conn_str, timeout=10) as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT COALESCE(r.rubric_version_id, s.rubric_version_id) AS rv_id,
                       rv.version_label
                FROM dbo.session s
                LEFT JOIN dbo.report r ON r.session_id = s.id AND r.is_current = 1
                LEFT JOIN dbo.rubric_version rv ON rv.id = COALESCE(r.rubric_version_id, s.rubric_version_id)
                WHERE s.id = ?
                """,
                session_uuid,
            )
            row = cur.fetchone()
            if not row or not row[0]:
                return None
            rv_id = sql_ids.canonical_identifier(row[0])
            version_label = str(row[1]) if row[1] else "published"

            cur.execute(
                "SELECT area_key, weight FROM dbo.rubric_area WHERE rubric_version_id = ?",
                rv_id,
            )
            area_weights: dict[str, float] = {}
            for area_key, weight in cur.fetchall():
                if area_key and weight is not None:
                    w = float(weight)
                    area_weights[str(area_key).lower().strip()] = round(w * 100.0 if w <= 1.0 else w, 2)

            thresholds: dict[str, dict] = {}
            try:
                cur.execute(
                    "SELECT metric_key, thresholds_json FROM dbo.rubric_metric_value WHERE rubric_version_id = ?",
                    rv_id,
                )
                for m_key, raw_json in cur.fetchall():
                    if m_key and raw_json:
                        parsed = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
                        if isinstance(parsed, dict):
                            thresholds[str(m_key)] = parsed
            except Exception:
                pass

            return {
                "rubricVersionId": rv_id,
                "versionLabel": version_label,
                "areaWeights": area_weights,
                "thresholds": thresholds,
            }
    except Exception as exc:
        logger.warning(f"Aviso cargando snapshot de rúbrica para sesión {session_uuid}: {exc}")
        return None


@app.get("/sessions/{session_id}/report")
@app.get("/v1/sessions/{session_id}/report")
@app.get("/api/sessions/{session_id}/report")
@app.get("/v1/api/sessions/{session_id}/report")
def get_session_report(
    session_id: str,
    user: dict = Depends(verify_token),
    response: Response = None,
):
    """Obtiene el reporte consolidado normalizado desde Blob Storage y Azure SQL"""
    session_id = sql_ids.canonical_identifier(session_id)
    if response is not None:
        response.headers["Cache-Control"] = "no-store"
    access = spokesperson_store.require_session_access(SQL_CONN_STR, user, session_id, read_only=True)
    scenario_title = "Simulación de Vocería en Crisis"
    report_data = None

    # 1. Validar estado de la sesión en Azure SQL si está configurado
    if SQL_CONN_STR:
        try:
            conn_str = _normalize_sql_conn_str(SQL_CONN_STR)
            valid_uuid = access.get("id") or _safe_uuid(session_id) or str(uuid.uuid5(uuid.NAMESPACE_DNS, session_id))
            with sql_ids.connect_sql(conn_str, timeout=10) as conn:
                cur = conn.cursor()
                cur.execute("""
                    SELECT s.status, sc.title
                    FROM session s
                    LEFT JOIN scenario sc ON s.scenario_id = sc.id
                    WHERE s.id = ?
                """, valid_uuid)
                s_row = cur.fetchone()
                if s_row:
                    s_status = (s_row[0] or "").lower()
                    if s_row[1]:
                        scenario_title = s_row[1]
                    if s_status in ["created", "consented", "analyzing", "processing"]:
                        raise HTTPException(
                            status_code=409,
                            detail="El análisis de la sesión no ha finalizado"
                        )
                    if s_status == "failed":
                        cur.execute("""
                            SELECT TOP 1 failure_reason 
                            FROM analysis_job 
                            WHERE session_id = ? 
                            ORDER BY created_at DESC
                        """, valid_uuid)
                        aj_row = cur.fetchone()
                        fail_reason = aj_row[0] if aj_row and aj_row[0] else "El análisis de la sesión falló durante el procesamiento."
                        raise HTTPException(
                            status_code=422,
                            detail=fail_reason
                        )
        except HTTPException:
            raise
        except Exception as sqle:
            logger.warning(f"Aviso al verificar estado previo de sesión ({session_id}): {sqle}")

    # 2. Intentar leer desde analysis_pipeline_result (pipeline = 'fusion') en Azure SQL
    report_data = None
    if SQL_CONN_STR:
        try:
            conn_str = _normalize_sql_conn_str(SQL_CONN_STR)
            valid_uuid = access.get("id") or _safe_uuid(session_id) or str(uuid.uuid5(uuid.NAMESPACE_DNS, session_id))
            with sql_ids.connect_sql(conn_str, timeout=10) as conn:
                cur = conn.cursor()
                cur.execute("""
                    SELECT TOP 1 apr.summary_json
                    FROM analysis_pipeline_result apr
                    JOIN analysis_job aj ON apr.analysis_job_id = aj.id
                    WHERE aj.session_id = ? AND apr.pipeline = 'fusion'
                    ORDER BY apr.created_at DESC
                """, valid_uuid)
                apr_row = cur.fetchone()
                if apr_row and apr_row[0]:
                    report_data = json.loads(apr_row[0])
        except Exception as sqle:
            logger.warning(f"Aviso al leer fusion de analysis_pipeline_result ({session_id}): {sqle}")

    # 3. Intentar leer desde Azure Blob Storage si no se halló en SQL
    if STORAGE_CONN_STR and not report_data:
        try:
            blob_service_client = BlobServiceClient.from_connection_string(STORAGE_CONN_STR)
            container_client = blob_service_client.get_container_client("reports")
            report_blob_name = f"{access.get('external_session_id') or session_id}_report.json"
            blob_client = container_client.get_blob_client(report_blob_name)

            if blob_client.exists():
                content = blob_client.download_blob().readall()
                report_data = json.loads(content.decode("utf-8"))
        except Exception as e:
            logger.warning(f"Aviso al leer reporte desde Blob Storage ({session_id}): {e}")

    # 4. Si aún no hay report_data, reconstruir desde tablas report y area_score
    sql_report = None
    if SQL_CONN_STR and not report_data:
        try:
            conn_str = _normalize_sql_conn_str(SQL_CONN_STR)
            with sql_ids.connect_sql(conn_str, timeout=10) as conn:
                cur = conn.cursor()
                cur.execute("""
                    SELECT r.id, r.overall_score, r.narrative_strengths, r.narrative_improvements,
                           r.cross_signal_observation, r.generated_at, s.status as session_status
                    FROM report r
                    JOIN session s ON r.session_id = s.id
                    WHERE s.id = ? AND r.is_current = 1
                """, access['id'])
                row = cur.fetchone()
                if row:
                    report_id, overall_score, strengths_raw, improvements_raw, cross_signal, gen_at, sess_status = row
                    strengths = json.loads(strengths_raw) if strengths_raw else []
                    improvements = json.loads(improvements_raw) if improvements_raw else []

                    # Leer area_scores usando JOIN con rubric_area
                    cur.execute("""
                        SELECT ra.area_key, a.value
                        FROM area_score a
                        JOIN rubric_area ra ON a.rubric_area_id = ra.id
                        WHERE a.report_id = ?
                    """, report_id)
                    area_scores_list = [{"area": r[0], "value": r[1]} for r in cur.fetchall()]

                    sql_report = {
                        "sessionId": session_id,
                        "session_id": session_id,
                        "overallScore": overall_score,
                        "status": "completed",
                        "narrative": {
                            "strengths": strengths,
                            "improvements": improvements,
                            "crossSignal": cross_signal or "",
                            "visum": {
                                "sintesisEjecutiva": {
                                    "diagnosticoGeneral": "Evaluación estructurada completada.",
                                    "fortalezaPrincipal": strengths[0] if strengths else "",
                                    "focoDesarrollo": improvements[0] if improvements else "",
                                    "continuidadRecomendada": "Entrenamiento continuo en vocería de crisis."
                                },
                                "formulaRecomendada": "Reconocer el impacto -> Explicar certezas -> Acciones en curso.",
                                "hallazgosTransversales": "Desempeño registrado en sistema de evaluación."
                            }
                        },
                        "areaScores": area_scores_list,
                        "generatedAt": gen_at.isoformat() if gen_at else datetime.now(timezone.utc).isoformat()
                    }
        except Exception as sqle:
            logger.warning(f"Aviso al consultar reporte en Azure SQL ({session_id}): {sqle}")

    final_report = report_data or sql_report

    if not final_report:
        raise HTTPException(
            status_code=409,
            detail="El análisis de la sesión no ha finalizado"
        )

    # 5. Evaluar retención UK GDPR y generar SAS URL solo si está permitida y existe
    retention_eval = _evaluate_session_recording_retention(access["id"])
    if retention_eval["allowed"]:
        playback_sas_url, storage_unavailable_reason = _generate_playback_sas_url(
            session_id,
            check_exists=bool(SQL_CONN_STR),
            external_session_id=access.get("external_session_id"),
        )
        recording_available = playback_sas_url is not None
        recording_unavailable_reason = None if recording_available else storage_unavailable_reason
    else:
        playback_sas_url = None
        recording_available = False
        recording_unavailable_reason = retention_eval["reason"]

    # 6. Extraer y formatear datos garantizando compatibilidad con contrato OpenAPI
    overall = final_report.get("overallScore")
    if overall is None:
        overall = final_report.get("puntuacion_global", {}).get("score_general", 75)
    narrative_obj = final_report.get("narrative") or {}
    visum = narrative_obj.get("visum") or final_report.get("informe_ejecutivo_visum") or {}

    sintesis_ej = visum.get("sintesisEjecutiva") or visum.get("sintesis_ejecutiva") or {}
    visum_executive = {
        "sintesisEjecutiva": {
            "diagnosticoGeneral": sintesis_ej.get("diagnosticoGeneral", sintesis_ej.get("diagnostico_general", "")),
            "fortalezaPrincipal": sintesis_ej.get("fortalezaPrincipal", sintesis_ej.get("fortaleza_principal", "")),
            "focoDesarrollo": sintesis_ej.get("focoDesarrollo", sintesis_ej.get("foco_desarrollo", "")),
            "continuidadRecomendada": sintesis_ej.get("continuidadRecomendada", sintesis_ej.get("continuidad_recomendada", ""))
        },
        "formulaRecomendada": visum.get("formulaRecomendada") or visum.get("desempeno_observado", {}).get("formula_practica_recomendada", "Secuencia en 3 pasos: Reconocer el impacto -> Explicar certezas -> Acciones en curso."),
        "hallazgosTransversales": visum.get("hallazgosTransversales") or visum.get("hallazgos_transversales") or ""
    }

    metrics_obj = final_report.get("metrics") or {}
    vision_m = metrics_obj.get("vision") or {}
    audio_m = metrics_obj.get("audio") or {}

    dur_secs = float(audio_m.get("duracionSegundos", audio_m.get("duracion_segundos", 0.0)) or 0.0)
    raw_evidence_dur = (final_report.get("recordingEvidence") or {}).get("durationSeconds")
    raw_report_dur = final_report.get("durationSeconds")
    valid_evidence_dur = float(raw_evidence_dur) if raw_evidence_dur and float(raw_evidence_dur) >= 1.0 else 0.0
    valid_report_dur = float(raw_report_dur) if raw_report_dur and float(raw_report_dur) >= 1.0 else 0.0
    playback_dur_secs = valid_evidence_dur or valid_report_dur or dur_secs or 0.0
    metrics_summary = {
        "eyeContactPct": vision_m.get("eyeContactPct", vision_m.get("contacto_visual_porcentaje", 0.0)),
        "shoulderStabilityScore": vision_m.get("shoulderStabilityScore", vision_m.get("average_posture_score", 0.0)),
        "wpm": audio_m.get("wpmGlobal", audio_m.get("wpm", 0.0)),
        "fillerWordsCount": len(audio_m.get("muletillasDetectadas", audio_m.get("muletillas_detectadas", []))),
        "fillerWordsDensityPct": audio_m.get("densidadMuletillasPct", audio_m.get("densidad_muletillas_pct", 0.0)),
        "durationSeconds": dur_secs
    }

    area_scores = final_report.get("areaScores")
    if not area_scores and "puntuacion_global" in final_report and "areas" in final_report["puntuacion_global"]:
        areas_dict = final_report["puntuacion_global"]["areas"]
        area_scores = [{"area": k, "value": v} for k, v in areas_dict.items()]

    rubric_snapshot = _load_session_rubric_snapshot(access["id"])
    enriched_area_scores = []
    weights_map = (rubric_snapshot or {}).get("areaWeights") or {}
    for item in (area_scores or []):
        if isinstance(item, dict):
            entry = dict(item)
            area_k = str(entry.get("area") or "").lower().strip()
            if area_k in weights_map and "weight" not in entry:
                entry["weight"] = weights_map[area_k]
            enriched_area_scores.append(entry)

    return {
        "sessionId": session_id,
        "session_id": session_id,
        "status": "completed",
        "overallScore": int(round(overall)),
        "scenarioTitle": final_report.get("scenarioTitle") or scenario_title,
        "generatedAt": final_report.get("processedAt") or final_report.get("processed_at") or final_report.get("generatedAt") or datetime.now(timezone.utc).isoformat(),
        "recordingUrl": playback_sas_url,
        "recordingAvailable": recording_available,
        "recordingUnavailableReason": recording_unavailable_reason,
        "recordingExpiresAt": retention_eval["expiresAt"],
        "retentionPolicy": retention_eval["effectivePolicy"],
        "durationSeconds": playback_dur_secs,
        "narrative": {
            "strengths": narrative_obj.get("strengths", []),
            "improvements": narrative_obj.get("improvements", []),
            "crossSignal": narrative_obj.get("crossSignal") or visum.get("observacion_senal_cruzada", ""),
            "visum": visum_executive
        },
        "areaScores": enriched_area_scores,
        **({"rubricConfig": rubric_snapshot} if rubric_snapshot else {}),
        "visumExecutive": visum_executive,
        "metricsSummary": metrics_summary,
        "metrics": metrics_obj,
        "governance": final_report.get("governance") or {
            "pipelineConfidenceScore": 70.0,
            "interChannelDisparityDelta": 0.0,
            "requiresHumanReview": False,
            "rubricVersionCode": "published"
        },
        "puntuacion_global": final_report.get("puntuacion_global", {}),
        "transcript": final_report.get("transcript") or "",
        "dialogueTurns": final_report.get("dialogueTurns") or []
    }


@app.get("/sessions/{session_id}/report/pdf")
@app.get("/v1/sessions/{session_id}/report/pdf")
@app.get("/api/sessions/{session_id}/report/pdf")
@app.get("/v1/api/sessions/{session_id}/report/pdf")
def download_session_report_pdf(session_id: str, user: dict = Depends(verify_token)):
    session_id = sql_ids.canonical_identifier(session_id)
    # Use the same authorization, session state and normalized data as the report view.
    report = get_session_report(session_id, user=user)
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", session_id)[:100] or "sesion"
    return Response(
        content=build_report_pdf(report),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="reporte-voxready-{safe_id}.pdf"',
                 "Cache-Control": "no-store"},
    )


# Configuración maestra. Los tipos técnicos se mantienen separados de etiquetas UI.
MasterText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
MasterTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
ClientName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class MasterQuestionInput(BaseModel):
    id: uuid.UUID | None = None
    text: MasterText


class MasterTopicRequest(BaseModel):
    name: MasterTitle
    context: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    optics: Literal['empathetic', 'formal', 'technical']
    audience: Literal['leadership', 'frontline', 'technical']
    keyMessages: list[MasterText] = Field(default_factory=list)
    redLines: list[MasterText] = Field(default_factory=list)
    questions: list[MasterQuestionInput] = Field(default_factory=list)

    @field_validator('questions', mode='before')
    @classmethod
    def question_strings(cls, questions):
        return [{"text": q} if isinstance(q, str) else q for q in questions] if isinstance(questions, list) else questions


class MasterScenarioRequest(BaseModel):
    title: MasterTitle
    category: Literal['health', 'operational', 'reputational']
    difficulty: Literal['basic', 'intermediate', 'hard']
    estimatedMinutes: Annotated[int, Field(strict=True, gt=0)]
    clientId: uuid.UUID
    questionIds: Annotated[list[uuid.UUID], Field(min_length=1)]

    @field_validator('questionIds')
    @classmethod
    def distinct_questions(cls, questions):
        if len(set(questions)) != len(questions):
            raise ValueError('No se puede seleccionar una pregunta dos veces.')
        return questions


class MasterStatusRequest(BaseModel):
    status: Literal['active', 'archived']


class MasterClientRequest(BaseModel):
    name: ClientName
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    status: Literal['active', 'suspended'] = 'active'
    spokespersonIds: list[uuid.UUID] = Field(default_factory=list)


class MasterSpokespersonLinkRequest(BaseModel):
    spokespersonIds: list[uuid.UUID] = Field(default_factory=list)


class MicrolessonRequest(BaseModel):
    clientId: uuid.UUID
    scenarioId: uuid.UUID
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    topicTag: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None
    durationMinutes: Annotated[int, Field(strict=True, gt=0, le=1440)] | None = None
    learningObjective: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    theoryContent: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    exampleContent: str | None = None
    status: Literal['active', 'archived']

    @field_validator('topicTag', 'exampleContent', mode='before')
    @classmethod
    def optional_text(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class MicrolessonVideoUploadRequest(BaseModel):
    fileName: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    contentType: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    sizeBytes: Annotated[int, Field(strict=True, gt=0)]


class MicrolessonVideoFinalizeRequest(MicrolessonVideoUploadRequest):
    blobPath: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class MicrolessonAssignmentRequest(BaseModel):
    userIds: Annotated[list[uuid.UUID], Field(min_length=1, max_length=100)]
    sortOrder: Annotated[int, Field(strict=True, gt=0)]

    @field_validator('userIds')
    @classmethod
    def distinct_users(cls, users):
        if len(set(users)) != len(users):
            raise ValueError('No se puede asignar al mismo vocero dos veces.')
        return users


class MicrolessonAssignmentOrderRequest(BaseModel):
    sortOrder: Annotated[int, Field(strict=True, gt=0)]


class MetricThresholdUpdate(BaseModel):
    key: str
    thresholds: dict[str, float]


class MetricDraftUpdate(BaseModel):
    revision: int = Field(ge=1)
    metrics: list[MetricThresholdUpdate]


class MetricPublishRequest(BaseModel):
    revision: int = Field(ge=1)


@app.get('/api/master/dashboard', response_model=MasterDashboardResponse)
@app.get('/v1/master/dashboard', response_model=MasterDashboardResponse)
@app.get('/v1/api/master/dashboard', response_model=MasterDashboardResponse)
def master_dashboard(response: Response, user: dict = Depends(verify_token)):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return master_dashboard_store.dashboard(cursor)


@app.get('/v1/master/rubric')
@app.get('/api/master/rubric')
@app.get('/v1/api/master/rubric')
def master_rubric(response: Response, version: str | None = Query(None, min_length=1, max_length=20),
                  user: dict = Depends(verify_token)):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return rubric_store.current(cursor, version)


@app.put('/v1/master/rubric')
@app.put('/api/master/rubric')
@app.put('/v1/api/master/rubric')
def master_save_rubric(payload: RubricDraftUpdate, response: Response,
                       user: dict = Depends(verify_token)):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        actor = master_store.resolve_user(cursor, user, master=True)
        return rubric_store.save_draft(cursor, payload, actor['id'])


@app.post('/v1/master/rubric/publish')
@app.post('/api/master/rubric/publish')
@app.post('/v1/api/master/rubric/publish')
def master_publish_rubric(payload: RubricPublishRequest, response: Response,
                          user: dict = Depends(verify_token)):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        actor = master_store.resolve_user(cursor, user, master=True)
        return rubric_store.publish_draft(cursor, payload, actor['id'])


@app.delete('/v1/master/rubric', status_code=204)
@app.delete('/api/master/rubric', status_code=204)
@app.delete('/v1/api/master/rubric', status_code=204)
def master_discard_rubric(payload: RubricDiscardRequest, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        rubric_store.discard_draft(cursor, payload)


@app.get('/api/master/metrics')
@app.get('/v1/api/master/metrics')
def master_metrics(user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return metrics_store.current(cursor)


@app.get('/api/master/metrics/latest')
@app.get('/v1/api/master/metrics/latest')
def master_latest_metrics(user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return metrics_store.latest_published(cursor)


@app.post('/api/master/metrics/draft', status_code=201)
@app.post('/v1/api/master/metrics/draft', status_code=201)
def master_create_metric_draft(user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return metrics_store.create_draft(cursor)


@app.put('/api/master/metrics/draft/{draft_id}')
@app.put('/v1/api/master/metrics/draft/{draft_id}')
def master_save_metric_draft(draft_id: uuid.UUID, payload: MetricDraftUpdate,
                             user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return metrics_store.save_draft(cursor, draft_id, payload.revision, payload.metrics)


@app.post('/api/master/metrics/draft/{draft_id}/publish')
@app.post('/v1/api/master/metrics/draft/{draft_id}/publish')
def master_publish_metric_draft(draft_id: uuid.UUID, payload: MetricPublishRequest,
                                user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return metrics_store.publish_draft(cursor, draft_id, payload.revision)


@app.delete('/api/master/metrics/draft/{draft_id}', status_code=204)
@app.delete('/v1/api/master/metrics/draft/{draft_id}', status_code=204)
def master_discard_metric_draft(draft_id: uuid.UUID, payload: MetricPublishRequest,
                                user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        metrics_store.discard_draft(cursor, draft_id, payload.revision)


@app.get('/api/master/clients')
@app.get('/v1/api/master/clients')
def master_clients(
    status: Literal['active', 'suspended', 'all'] = 'active',
    user: dict = Depends(verify_token),
):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        items = client_store.list_clients(cursor, status)
        return {"items": items, "total": len(items)}


class ClientStatusRequest(BaseModel):
    model_config = {'extra': 'forbid'}
    status: Literal['active', 'suspended']


@app.patch('/api/master/clients/{client_id}/status')
@app.patch('/v1/api/master/clients/{client_id}/status')
def master_client_status(client_id: uuid.UUID, payload: ClientStatusRequest, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return client_store.set_status(cursor, client_id, payload.status)


class ClientDescriptionRequest(BaseModel):
    model_config = {'extra': 'forbid'}
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


@app.patch('/api/master/clients/{client_id}/description')
@app.patch('/v1/api/master/clients/{client_id}/description')
def master_client_description(client_id: uuid.UUID, payload: ClientDescriptionRequest, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return client_store.update_description(cursor, client_id, payload.description or None)


class RetentionPolicyUpdateRequest(BaseModel):
    model_config = {'extra': 'forbid'}
    keep: Literal['full_recording', 'metrics_only']
    termDays: Annotated[int, Field(strict=True)] | None = None


@app.get('/api/master/clients/{client_id}/retention-policy')
@app.get('/v1/api/master/clients/{client_id}/retention-policy')
def master_get_client_retention_policy(
    client_id: uuid.UUID,
    response: Response,
    user: dict = Depends(verify_token),
):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return retention_store.get_client_retention_policy(cursor, client_id)


@app.put('/api/master/clients/{client_id}/retention-policy')
@app.put('/v1/api/master/clients/{client_id}/retention-policy')
def master_update_client_retention_policy(
    client_id: uuid.UUID,
    payload: RetentionPolicyUpdateRequest,
    response: Response,
    user: dict = Depends(verify_token),
):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user, master=True)
        return retention_store.update_client_retention_policy(
            cursor,
            client_id,
            actor_user_id=profile['id'],
            keep=payload.keep,
            term_days=payload.termDays,
        )


class RetentionRunRequest(BaseModel):
    model_config = {'extra': 'forbid'}
    dryRun: bool = True
    clientId: uuid.UUID | None = None
    batchSize: Annotated[int, Field(strict=True, ge=1, le=500)] = 50


@app.post('/api/master/retention/run')
@app.post('/v1/api/master/retention/run')
def master_run_retention_job(
    payload: RetentionRunRequest,
    response: Response,
    user: dict = Depends(verify_token),
):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user, master=True)
        if payload.clientId is not None:
            retention_store._require_active_client(cursor, payload.clientId)

    try:
        return retention_job.run_retention_sweep(
            sql_connection_string=_normalize_sql_conn_str(SQL_CONN_STR),
            storage_connection_string=STORAGE_CONN_STR,
            container_name=CONTAINER_NAME,
            dry_run=payload.dryRun,
            batch_size=payload.batchSize,
            client_id=str(payload.clientId) if payload.clientId else None,
            actor_user_id=profile['id'],
        )
    except RuntimeError as exc:
        raise retention_store.RetentionProblem(
            503,
            "retention_job_unavailable",
            str(exc),
        )


@app.get('/api/master/retention/runs')
@app.get('/v1/api/master/retention/runs')
def master_list_retention_runs(
    response: Response,
    client_id: uuid.UUID | None = Query(None, alias='clientId'),
    limit: int = Query(25, ge=1, le=100),
    user: dict = Depends(verify_token),
):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        items = retention_job.list_recent_retention_runs(
            cursor,
            client_id=str(client_id) if client_id else None,
            limit=limit,
        )
        return {"items": items, "total": len(items)}


class DeletionRequestCreatePayload(BaseModel):
    model_config = {'extra': 'forbid'}
    scope: Literal['single_session', 'all_recordings', 'full_account']
    sessionId: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class DeletionRequestProcessPayload(BaseModel):
    model_config = {'extra': 'forbid'}
    decision: Literal['approve', 'reject']
    resolutionNote: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


@app.post('/me/deletion-requests', status_code=201)
@app.post('/v1/me/deletion-requests', status_code=201)
@app.post('/api/me/deletion-requests', status_code=201)
@app.post('/v1/api/me/deletion-requests', status_code=201)
def create_my_deletion_request(
    payload: DeletionRequestCreatePayload,
    response: Response,
    user: dict = Depends(verify_token),
):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        return deletion_store.create_deletion_request(
            cursor,
            profile,
            scope=payload.scope,
            session_id=payload.sessionId,
            reason=payload.reason,
        )


@app.get('/me/deletion-requests')
@app.get('/v1/me/deletion-requests')
@app.get('/api/me/deletion-requests')
@app.get('/v1/api/me/deletion-requests')
def list_my_deletion_requests(
    response: Response,
    user: dict = Depends(verify_token),
):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        items = deletion_store.list_my_deletion_requests(cursor, profile)
        return {"items": items, "total": len(items)}


@app.get('/api/master/deletion-requests')
@app.get('/v1/api/master/deletion-requests')
def master_list_deletion_requests(
    response: Response,
    status: str = Query('pending'),
    client_id: uuid.UUID | None = Query(None, alias='clientId'),
    limit: int = Query(50, ge=1, le=100),
    user: dict = Depends(verify_token),
):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        items = deletion_store.list_deletion_requests(
            cursor,
            status=status,
            client_id=str(client_id) if client_id else None,
            limit=limit,
        )
        return {"items": items, "total": len(items)}


@app.post('/api/master/deletion-requests/{request_id}/process')
@app.post('/v1/api/master/deletion-requests/{request_id}/process')
def master_process_deletion_request(
    request_id: uuid.UUID,
    payload: DeletionRequestProcessPayload,
    response: Response,
    user: dict = Depends(verify_token),
):
    response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user, master=True)
        return deletion_store.process_deletion_request(
            cursor,
            str(request_id),
            actor_profile=profile,
            decision=payload.decision,
            resolution_note=payload.resolutionNote,
            storage_connection_string=STORAGE_CONN_STR,
            container_name=CONTAINER_NAME,
        )


@app.post('/api/master/clients', status_code=201)
@app.post('/v1/api/master/clients', status_code=201)
def master_create_client(payload: MasterClientRequest, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        client = client_store.create_client(cursor, payload.name, payload.status, payload.description or None)
        client_store.link_spokespersons(cursor, client["id"], payload.spokespersonIds)
        return client


@app.get('/api/master/spokespersons')
@app.get('/v1/api/master/spokespersons')
def master_spokespersons(
    client_id: uuid.UUID | None = Query(None, alias='clientId'),
    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)] = '',
    user: dict = Depends(verify_token),
):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        items = client_store.list_spokespersons(cursor, client_id=client_id, query=query)
        return {"items": items, "total": len(items)}


@app.get('/api/master/clients/{client_id}/spokespersons')
@app.get('/v1/api/master/clients/{client_id}/spokespersons')
def master_client_spokespersons(client_id: uuid.UUID, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        items = client_store.list_client_spokespersons(cursor, client_id)
        return {"items": items, "total": len(items)}


@app.get('/api/master/clients/{client_id}/spokespersons/{spokesperson_id}/progress')
@app.get('/v1/api/master/clients/{client_id}/spokespersons/{spokesperson_id}/progress')
def master_client_spokesperson_progress(
    client_id: uuid.UUID,
    spokesperson_id: uuid.UUID,
    lastN: int = 5,
    user: dict = Depends(verify_token),
):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        member_id, target_client_id = client_store.require_client_spokesperson(
            cursor, client_id, spokesperson_id
        )
        return progress_store.progress_for_spokesperson(cursor, member_id, target_client_id, lastN)


@app.get('/api/clients/{client_id}/spokespersons/{spokesperson_id}/reports')
@app.get('/v1/api/clients/{client_id}/spokespersons/{spokesperson_id}/reports')
def spokesperson_reports_history(
    client_id: uuid.UUID, spokesperson_id: uuid.UUID,
    page: Annotated[int, Query(ge=1)] = 1,
    user: dict = Depends(verify_token),
    response: Response = None,
):
    if response is not None:
        response.headers['Cache-Control'] = 'no-store'
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user, allow_unassigned_master=True)
        if profile['role'] != 'master_config' and (
            profile['role'] != 'client_admin' or str(profile['client_id']) != str(client_id)
        ):
            raise HTTPException(403, 'No tienes acceso a estos informes.')
        member_id, target_client_id = client_store.require_client_spokesperson(cursor, client_id, spokesperson_id)
        return progress_store.report_history(cursor, member_id, target_client_id, page)


@app.post('/api/master/clients/{client_id}/spokespersons')
@app.post('/v1/api/master/clients/{client_id}/spokespersons')
def master_link_spokespersons(
    client_id: uuid.UUID,
    payload: MasterSpokespersonLinkRequest,
    user: dict = Depends(verify_token),
):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return client_store.link_spokespersons(cursor, client_id, payload.spokespersonIds)


@app.get('/api/client/spokespersons')
@app.get('/v1/api/client/spokespersons')
def client_spokespersons(user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        if profile['role'] != 'client_admin':
            raise HTTPException(403, 'Se requiere el rol client_admin.')
        items = client_store.list_client_spokespersons(cursor, profile['client_id'])
        return {'items': items, 'total': len(items)}


@app.get('/api/client/usage')
@app.get('/v1/api/client/usage')
def client_usage_summary(
    days: int = Query(30),
    user_id: uuid.UUID | None = Query(None, alias='userId'),
    scenario_id: uuid.UUID | None = Query(None, alias='scenarioId'),
    user: dict = Depends(verify_token),
):
    if days not in (7, 30, 90):
        raise HTTPException(422, 'days debe ser 7, 30 o 90.')
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        if profile['role'] != 'client_admin':
            raise HTTPException(403, 'Se requiere el rol client_admin.')
        return client_usage.get_usage(
            cursor,
            profile['client_id'],
            days=days,
            user_id=user_id,
            scenario_id=scenario_id,
        )


@app.get('/api/client/usage/recent')
@app.get('/v1/api/client/usage/recent')
def client_recent_activity(
    days: int = Query(30),
    user_id: uuid.UUID | None = Query(None, alias='userId'),
    scenario_id: uuid.UUID | None = Query(None, alias='scenarioId'),
    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)] = '',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias='pageSize', ge=1, le=20)] = 5,
    user: dict = Depends(verify_token),
):
    if days not in (7, 30, 90):
        raise HTTPException(422, 'days debe ser 7, 30 o 90.')
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        if profile['role'] != 'client_admin':
            raise HTTPException(403, 'Se requiere el rol client_admin.')
        return client_usage.get_recent_activity(
            cursor,
            profile['client_id'],
            days=days,
            user_id=user_id,
            scenario_id=scenario_id,
            query=query,
            page=page,
            page_size=page_size,
        )


@app.get('/api/client/spokespersons/{spokesperson_id}/detail')
@app.get('/v1/api/client/spokespersons/{spokesperson_id}/detail')
def client_spokesperson_detail(
    spokesperson_id: uuid.UUID,
    days: int = Query(30),
    user: dict = Depends(verify_token),
):
    if days not in (7, 30, 90):
        raise HTTPException(422, 'days debe ser 7, 30 o 90.')
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        if profile['role'] != 'client_admin':
            raise HTTPException(403, 'Se requiere el rol client_admin.')
        return client_usage.get_spokesperson_detail(
            cursor, profile['client_id'], spokesperson_id, days=days,
        )


@app.get('/api/client/spokespersons/{spokesperson_id}/sessions')
@app.get('/v1/api/client/spokespersons/{spokesperson_id}/sessions')
def client_spokesperson_sessions(
    spokesperson_id: uuid.UUID,
    days: int = Query(30),
    status: Literal['all', 'completed', 'in_progress', 'abandoned'] = 'all',
    scenario_id: uuid.UUID | None = Query(None, alias='scenarioId'),
    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)] = '',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias='pageSize', ge=1, le=20)] = 5,
    user: dict = Depends(verify_token),
):
    if days not in (7, 30, 90):
        raise HTTPException(422, 'days debe ser 7, 30 o 90.')
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        if profile['role'] != 'client_admin':
            raise HTTPException(403, 'Se requiere el rol client_admin.')
        return client_usage.get_spokesperson_sessions(
            cursor,
            profile['client_id'],
            spokesperson_id,
            days=days,
            status=status,
            scenario_id=scenario_id,
            query=query,
            page=page,
            page_size=page_size,
        )


@app.get('/api/client/spokespersons/{spokesperson_id}/microlessons')
@app.get('/v1/api/client/spokespersons/{spokesperson_id}/microlessons')
def client_spokesperson_microlessons(
    spokesperson_id: uuid.UUID,
    days: int = Query(30),
    status: Literal['all', 'assigned', 'in_progress', 'completed', 'revoked'] = 'all',
    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)] = '',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias='pageSize', ge=1, le=20)] = 5,
    user: dict = Depends(verify_token),
):
    if days not in (7, 30, 90):
        raise HTTPException(422, 'days debe ser 7, 30 o 90.')
    with master_store.database(SQL_CONN_STR) as cursor:
        profile = master_store.resolve_user(cursor, user)
        if profile['role'] != 'client_admin':
            raise HTTPException(403, 'Se requiere el rol client_admin.')
        return client_usage.get_spokesperson_microlessons(
            cursor,
            profile['client_id'],
            spokesperson_id,
            days=days,
            status=status,
            query=query,
            page=page,
            page_size=page_size,
        )


@app.get('/api/master/topics')
@app.get('/v1/api/master/topics')
def master_topics(status: Literal['active', 'archived', 'all'] = 'active', user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        cursor.execute("""SELECT t.id,t.name,t.context,t.optics,t.audience,t.status,
            (SELECT COUNT(*) FROM dbo.question q WHERE q.topic_id=t.id AND q.status='active' AND q.in_bank=1 AND q.is_deleted=0) AS questionCount
            FROM dbo.topic t WHERE t.client_id IS NULL AND t.is_deleted=0 AND (?='all' OR t.status=?)
            ORDER BY t.created_at DESC,t.id""", status, status)
        topics = master_store.rows(cursor)
        for topic in topics:
            topic['id'] = str(topic['id'])
            scenarios = master_store.scenarios_for_topic(cursor, topic['id'])
            topic['scenarioCount'] = sum(s['status'] == 'active' for s in scenarios) if topic['status'] == 'active' else 0
            topic['clients'] = list({s['clientId']: {'id': s['clientId'], 'name': s['clientName']} for s in scenarios if s['status'] == 'active' and topic['status'] == 'active'}.values())
        return {'items': topics, 'total': len(topics)}


@app.get('/api/master/topics/{topic_id}')
@app.get('/v1/api/master/topics/{topic_id}')
def master_topic_detail(topic_id: uuid.UUID, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return master_store.topic_detail(cursor, str(topic_id))


@app.post('/api/master/topics', status_code=201)
@app.post('/v1/api/master/topics', status_code=201)
def master_create_topic(payload: MasterTopicRequest, user: dict = Depends(verify_token)):
    if any(q.id for q in payload.questions):
        raise HTTPException(422, 'Las preguntas de un tema nuevo deben crearse sin id.')
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        topic_id = str(uuid.uuid4())
        cursor.execute("INSERT INTO dbo.topic(id,client_id,name,context,optics,audience,status) VALUES(?,NULL,?,?,?,?,'active')", topic_id, payload.name, payload.context, payload.optics, payload.audience)
        master_store.save_messages(cursor, topic_id, 'topic_key_message', payload.keyMessages)
        master_store.save_messages(cursor, topic_id, 'topic_red_line', payload.redLines)
        master_store.save_questions(cursor, topic_id, payload.questions)
        return master_store.topic_detail(cursor, topic_id)


@app.put('/api/master/topics/{topic_id}')
@app.put('/v1/api/master/topics/{topic_id}')
def master_update_topic(topic_id: uuid.UUID, payload: MasterTopicRequest, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        topic_id = str(topic_id)
        master_store.require_topic(cursor, topic_id, lock=True)
        cursor.execute("UPDATE dbo.topic SET name=?,context=?,optics=?,audience=?,updated_at=SYSUTCDATETIME() WHERE id=?", payload.name, payload.context, payload.optics, payload.audience, topic_id)
        master_store.save_messages(cursor, topic_id, 'topic_key_message', payload.keyMessages)
        master_store.save_messages(cursor, topic_id, 'topic_red_line', payload.redLines)
        master_store.save_questions(cursor, topic_id, payload.questions)
        return master_store.topic_detail(cursor, topic_id)


@app.patch('/api/master/topics/{topic_id}/status')
@app.patch('/v1/api/master/topics/{topic_id}/status')
def master_topic_status(topic_id: uuid.UUID, payload: MasterStatusRequest, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        topic_id = str(topic_id)
        master_store.require_topic(cursor, topic_id, lock=True)
        cursor.execute("UPDATE dbo.topic SET status=?,updated_at=SYSUTCDATETIME() WHERE id=?", payload.status, topic_id)
        cursor.execute("UPDATE dbo.scenario SET status=?,updated_at=SYSUTCDATETIME() WHERE topic_id=? AND is_deleted=0", payload.status, topic_id)
        return master_store.topic_detail(cursor, topic_id)


@app.post('/api/master/topics/{topic_id}/scenarios', status_code=201)
@app.post('/v1/api/master/topics/{topic_id}/scenarios', status_code=201)
def master_create_scenario(topic_id: uuid.UUID, payload: MasterScenarioRequest, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        return master_store.save_scenario(cursor, str(topic_id), payload)


@app.put('/api/master/scenarios/{scenario_id}')
@app.put('/v1/api/master/scenarios/{scenario_id}')
def master_update_scenario(scenario_id: uuid.UUID, payload: MasterScenarioRequest, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        scenario_id = str(scenario_id)
        topic_id = master_store.scenario_topic(cursor, scenario_id)
        return master_store.save_scenario(cursor, topic_id, payload, scenario_id)


@app.patch('/api/master/scenarios/{scenario_id}/status')
@app.patch('/v1/api/master/scenarios/{scenario_id}/status')
def master_scenario_status(scenario_id: uuid.UUID, payload: MasterStatusRequest, user: dict = Depends(verify_token)):
    with master_store.database(SQL_CONN_STR) as cursor:
        master_store.resolve_user(cursor, user, master=True)
        scenario_id = str(scenario_id)
        topic_id = master_store.scenario_topic(cursor, scenario_id)
        topic_status = master_store.require_topic(cursor, topic_id, lock=True)
        if payload.status == 'active' and topic_status != 'active':
            raise HTTPException(409, 'Reactiva el tema antes de reactivar el escenario.')
        cursor.execute("UPDATE dbo.scenario SET status=?,updated_at=SYSUTCDATETIME() WHERE id=?", payload.status, scenario_id)
        return next(s for s in master_store.scenarios_for_topic(cursor, topic_id) if s['id'].lower() == scenario_id)


# Microlecciones. El maestro administra; el vocero solo lee contenido visible
# de su empresa y la misma regla de escenarios usada por el catalogo.
@app.get('/api/master/microlessons/clients')
@app.get('/v1/api/master/microlessons/clients')
def master_microlesson_clients(
    status: Literal['active', 'suspended', 'all'] = 'all',
    user: dict = Depends(verify_token),
):
    return microlesson_store.clients(SQL_CONN_STR, user, status)


@app.get('/api/master/microlessons/clients/{client_id}/scenarios')
@app.get('/v1/api/master/microlessons/clients/{client_id}/scenarios')
def master_microlesson_scenarios(
    client_id: uuid.UUID,
    status: Literal['active', 'archived', 'all'] = 'active',
    user: dict = Depends(verify_token),
):
    return microlesson_store.scenarios_for_client(SQL_CONN_STR, user, str(client_id), status)


@app.get('/api/master/microlessons/clients/{client_id}/spokespersons')
@app.get('/v1/api/master/microlessons/clients/{client_id}/spokespersons')
def master_microlesson_spokespersons(client_id: uuid.UUID, user: dict = Depends(verify_token)):
    return microlesson_store.spokespersons_for_client(SQL_CONN_STR, user, str(client_id))


@app.get('/api/master/microlessons')
@app.get('/v1/api/master/microlessons')
def master_microlessons(
    clientId: uuid.UUID | None = None,
    status: Literal['active', 'archived', 'all'] = 'all',
    user: dict = Depends(verify_token),
):
    return microlesson_store.list_master(SQL_CONN_STR, user, str(clientId) if clientId else None, status)


@app.get('/api/master/microlessons/{microlesson_id}')
@app.get('/v1/api/master/microlessons/{microlesson_id}')
def master_microlesson_detail(microlesson_id: uuid.UUID, user: dict = Depends(verify_token)):
    return microlesson_store.get_master(SQL_CONN_STR, user, str(microlesson_id))


@app.get('/api/master/microlessons/{microlesson_id}/assignments')
@app.get('/v1/api/master/microlessons/{microlesson_id}/assignments')
def master_microlesson_assignments(microlesson_id: uuid.UUID, user: dict = Depends(verify_token)):
    return microlesson_store.list_assignments_master(SQL_CONN_STR, user, str(microlesson_id))


@app.post('/api/master/microlessons/{microlesson_id}/assignments')
@app.post('/v1/api/master/microlessons/{microlesson_id}/assignments')
def master_assign_microlesson(microlesson_id: uuid.UUID, payload: MicrolessonAssignmentRequest,
                              user: dict = Depends(verify_token)):
    return microlesson_store.assign_master(SQL_CONN_STR, user, str(microlesson_id), payload)


@app.patch('/api/master/microlessons/{microlesson_id}/assignments/{assignment_id}/order')
@app.patch('/v1/api/master/microlessons/{microlesson_id}/assignments/{assignment_id}/order')
def master_order_microlesson_assignment(microlesson_id: uuid.UUID, assignment_id: uuid.UUID,
                                        payload: MicrolessonAssignmentOrderRequest,
                                        user: dict = Depends(verify_token)):
    return microlesson_store.order_assignment_master(SQL_CONN_STR, user, str(microlesson_id),
                                                     str(assignment_id), payload.sortOrder)


@app.post('/api/master/microlessons/{microlesson_id}/assignments/{assignment_id}/revoke')
@app.post('/v1/api/master/microlessons/{microlesson_id}/assignments/{assignment_id}/revoke')
def master_revoke_microlesson_assignment(microlesson_id: uuid.UUID, assignment_id: uuid.UUID,
                                         user: dict = Depends(verify_token)):
    return microlesson_store.revoke_assignment_master(SQL_CONN_STR, user, str(microlesson_id),
                                                      str(assignment_id))


@app.post('/api/master/microlessons', status_code=201)
@app.post('/v1/api/master/microlessons', status_code=201)
def master_create_microlesson(payload: MicrolessonRequest, user: dict = Depends(verify_token)):
    return microlesson_store.save(SQL_CONN_STR, user, payload)


@app.put('/api/master/microlessons/{microlesson_id}')
@app.put('/v1/api/master/microlessons/{microlesson_id}')
def master_update_microlesson(
    microlesson_id: uuid.UUID,
    payload: MicrolessonRequest,
    user: dict = Depends(verify_token),
):
    return microlesson_store.save(SQL_CONN_STR, user, payload, str(microlesson_id))


@app.patch('/api/master/microlessons/{microlesson_id}/status')
@app.patch('/v1/api/master/microlessons/{microlesson_id}/status')
def master_microlesson_status(
    microlesson_id: uuid.UUID,
    payload: MasterStatusRequest,
    user: dict = Depends(verify_token),
):
    return microlesson_store.set_status(SQL_CONN_STR, user, str(microlesson_id), payload.status)


_VIDEO_MIME_BY_EXTENSION = {
    '.mp4': {'video/mp4'},
    '.webm': {'video/webm'},
    '.mov': {'video/quicktime'},
}


def _validated_video(file_name: str, content_type: str, size_bytes: int):
    safe_source = re.split(r'[\\/]', file_name)[-1].strip()
    extension = os.path.splitext(safe_source)[1].lower()
    normalized_type = content_type.split(';', 1)[0].strip().lower()
    if extension not in _VIDEO_MIME_BY_EXTENSION or normalized_type not in _VIDEO_MIME_BY_EXTENSION[extension]:
        raise HTTPException(422, 'El video debe ser MP4, WebM o MOV y su MIME debe coincidir con la extension.')
    if size_bytes > MICROLESSON_VIDEO_MAX_BYTES:
        raise HTTPException(413, f'El video supera el limite de {MICROLESSON_VIDEO_MAX_BYTES // (1024 * 1024)} MB.')
    stem = os.path.splitext(safe_source)[0]
    stem = re.sub(r'[^A-Za-z0-9._-]+', '-', stem).strip('._-')[:120] or 'video'
    return f'{stem}{extension}', normalized_type


def _blob_service():
    if not STORAGE_CONN_STR:
        raise HTTPException(503, 'Azure Blob Storage no esta configurado.')
    try:
        return BlobServiceClient.from_connection_string(STORAGE_CONN_STR)
    except Exception:
        raise HTTPException(503, 'No se pudo conectar con Azure Blob Storage.') from None


def _delete_blob(blob_path: str | None):
    if not blob_path or not STORAGE_CONN_STR:
        return
    try:
        _blob_service().get_container_client(CONTAINER_NAME).delete_blob(blob_path, delete_snapshots='include')
    except Exception as error:
        logger.warning('No se pudo limpiar un video de microleccion en Blob Storage: %s', type(error).__name__)


def _playback_url(blob_path: str):
    service = _blob_service()
    try:
        blob = service.get_container_client(CONTAINER_NAME).get_blob_client(blob_path)
        if not blob.exists():
            raise HTTPException(404, 'El video no existe en Azure Blob Storage.')
        sas = generate_blob_sas(
            account_name=service.account_name,
            container_name=CONTAINER_NAME,
            blob_name=blob_path,
            account_key=service.credential.account_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.now(timezone.utc) + timedelta(minutes=60),
        )
        return f'https://{service.account_name}.blob.core.windows.net/{CONTAINER_NAME}/{blob_path}?{sas}'
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, 'No se pudo generar el acceso temporal al video.') from None


@app.post('/api/master/microlessons/{microlesson_id}/video-upload-url')
@app.post('/v1/api/master/microlessons/{microlesson_id}/video-upload-url')
def master_microlesson_video_upload_url(
    microlesson_id: uuid.UUID,
    payload: MicrolessonVideoUploadRequest,
    user: dict = Depends(verify_token),
):
    owner = microlesson_store.video_owner(SQL_CONN_STR, user, str(microlesson_id))
    safe_name, content_type = _validated_video(payload.fileName, payload.contentType, payload.sizeBytes)
    blob_path = f"microlessons/{owner['clientId']}/{owner['id']}/{uuid.uuid4()}-{safe_name}"
    service = _blob_service()
    expiry = datetime.now(timezone.utc) + timedelta(minutes=30)
    try:
        sas = generate_blob_sas(
            account_name=service.account_name,
            container_name=CONTAINER_NAME,
            blob_name=blob_path,
            account_key=service.credential.account_key,
            permission=BlobSasPermissions(create=True, write=True),
            expiry=expiry,
        )
    except Exception:
        raise HTTPException(503, 'No se pudo preparar la subida del video.') from None
    return {
        'uploadUrl': f'https://{service.account_name}.blob.core.windows.net/{CONTAINER_NAME}/{blob_path}?{sas}',
        'blobPath': blob_path,
        'fileName': safe_name,
        'contentType': content_type,
        'expiresAt': expiry.isoformat(),
        'maxSizeBytes': MICROLESSON_VIDEO_MAX_BYTES,
    }


@app.put('/api/master/microlessons/{microlesson_id}/video')
@app.put('/v1/api/master/microlessons/{microlesson_id}/video')
def master_finalize_microlesson_video(
    microlesson_id: uuid.UUID,
    payload: MicrolessonVideoFinalizeRequest,
    user: dict = Depends(verify_token),
):
    owner = microlesson_store.video_owner(SQL_CONN_STR, user, str(microlesson_id))
    safe_name, content_type = _validated_video(payload.fileName, payload.contentType, payload.sizeBytes)
    expected_prefix = f"microlessons/{owner['clientId']}/{owner['id']}/"
    if not payload.blobPath.startswith(expected_prefix) or '..' in payload.blobPath:
        raise HTTPException(422, 'La ruta del video no corresponde a esta microleccion.')
    service = _blob_service()
    try:
        properties = service.get_container_client(CONTAINER_NAME).get_blob_client(payload.blobPath).get_blob_properties()
        actual_size = int(properties.size)
        actual_type = (properties.content_settings.content_type or '').split(';', 1)[0].lower()
        if actual_size != payload.sizeBytes or actual_size > MICROLESSON_VIDEO_MAX_BYTES:
            raise HTTPException(422, 'El tamano del blob no coincide con el archivo declarado.')
        if actual_type != content_type:
            raise HTTPException(422, 'El tipo MIME almacenado no coincide con el video declarado.')
    except HTTPException:
        _delete_blob(payload.blobPath)
        raise
    except Exception:
        _delete_blob(payload.blobPath)
        raise HTTPException(422, 'No se encontro un video valido para confirmar.') from None
    try:
        old_path = microlesson_store.set_video(
            SQL_CONN_STR, user, str(microlesson_id), payload.blobPath,
            safe_name, content_type, payload.sizeBytes,
        )
    except Exception:
        _delete_blob(payload.blobPath)
        raise
    if old_path and old_path != payload.blobPath:
        _delete_blob(old_path)
    return microlesson_store.get_master(SQL_CONN_STR, user, str(microlesson_id))


@app.delete('/api/master/microlessons/{microlesson_id}/video')
@app.delete('/v1/api/master/microlessons/{microlesson_id}/video')
def master_remove_microlesson_video(microlesson_id: uuid.UUID, user: dict = Depends(verify_token)):
    old_path = microlesson_store.clear_video(SQL_CONN_STR, user, str(microlesson_id))
    _delete_blob(old_path)
    return microlesson_store.get_master(SQL_CONN_STR, user, str(microlesson_id))


@app.get('/api/master/microlessons/{microlesson_id}/video-url')
@app.get('/v1/api/master/microlessons/{microlesson_id}/video-url')
def master_microlesson_video_url(microlesson_id: uuid.UUID, user: dict = Depends(verify_token)):
    path = microlesson_store.playback_path(SQL_CONN_STR, user, str(microlesson_id), master=True)
    return {'playbackUrl': _playback_url(path), 'expiresIn': 3600}


@app.get('/microlessons')
@app.get('/v1/microlessons')
def spokesperson_microlessons(user: dict = Depends(verify_token)):
    return microlesson_store.list_spokesperson(SQL_CONN_STR, user)


@app.get('/microlessons/recommendations')
@app.get('/v1/microlessons/recommendations')
def spokesperson_microlesson_recommendations(user: dict = Depends(verify_token)):
    return microlesson_store.recommendations(SQL_CONN_STR, user)


@app.post('/microlessons/{microlesson_id}/start')
@app.post('/v1/microlessons/{microlesson_id}/start')
def spokesperson_start_microlesson(microlesson_id: uuid.UUID, user: dict = Depends(verify_token)):
    return microlesson_store.start_spokesperson(SQL_CONN_STR, user, str(microlesson_id))


@app.post('/microlessons/{microlesson_id}/complete')
@app.post('/v1/microlessons/{microlesson_id}/complete')
def spokesperson_complete_microlesson(microlesson_id: uuid.UUID, user: dict = Depends(verify_token)):
    return microlesson_store.complete_spokesperson(SQL_CONN_STR, user, str(microlesson_id))


@app.post('/microlessons/{microlesson_id}/restart')
@app.post('/v1/microlessons/{microlesson_id}/restart')
def spokesperson_restart_microlesson(microlesson_id: uuid.UUID, user: dict = Depends(verify_token)):
    return microlesson_store.restart_spokesperson(SQL_CONN_STR, user, str(microlesson_id))


@app.get('/microlessons/{microlesson_id}')
@app.get('/v1/microlessons/{microlesson_id}')
def spokesperson_microlesson_detail(microlesson_id: uuid.UUID, user: dict = Depends(verify_token)):
    return microlesson_store.get_spokesperson(SQL_CONN_STR, user, str(microlesson_id))


@app.get('/microlessons/{microlesson_id}/video-url')
@app.get('/v1/microlessons/{microlesson_id}/video-url')
def spokesperson_microlesson_video_url(microlesson_id: uuid.UUID, user: dict = Depends(verify_token)):
    path = microlesson_store.playback_path(SQL_CONN_STR, user, str(microlesson_id))
    return {'playbackUrl': _playback_url(path), 'expiresIn': 3600}


def _issue_labeling_recording_url(evidence: dict, expires_at: datetime) -> str:
    """Verify the sealed object and issue a short-lived read-only SAS."""
    if not STORAGE_CONN_STR:
        raise LabelingProblem(503, "STORAGE_UNAVAILABLE", "Azure Blob Storage no está configurado.")
    service = BlobServiceClient.from_connection_string(STORAGE_CONN_STR)
    version_id = evidence.get("versionId")
    blob = service.get_blob_client(
        container=CONTAINER_NAME,
        blob=evidence["path"],
        version_id=version_id,
    )
    properties = blob.get_blob_properties()
    actual_etag = str(properties.etag or "").strip('"')
    expected_etag = str(evidence["etag"]).strip('"')
    actual_content_type = str(
        getattr(getattr(properties, "content_settings", None), "content_type", "") or ""
    ).strip().lower()
    expected_content_type = str(evidence["contentType"]).strip().lower()
    if (
        not actual_etag
        or actual_etag != expected_etag
        or not actual_content_type
        or actual_content_type != expected_content_type
    ):
        raise LabelingProblem(
            410,
            "RECORDING_RETAINED_OR_DELETED",
            "La evidencia de grabación ya no coincide con la versión sellada.",
            {"retentionState": "changed"},
        )
    credential = getattr(service.credential, "account_key", None)
    if not credential:
        raise LabelingProblem(503, "STORAGE_UNAVAILABLE", "No hay una credencial apta para emitir SAS.")
    sas = generate_blob_sas(
        account_name=service.account_name,
        container_name=CONTAINER_NAME,
        blob_name=evidence["path"],
        version_id=version_id,
        account_key=credential,
        permission=BlobSasPermissions(read=True),
        expiry=expires_at,
        protocol="https",
    )
    separator = "&" if "?" in blob.url else "?"
    return f"{blob.url}{separator}{sas}"


def _resolve_labeling_master(cursor, claims):
    return master_store.resolve_user(cursor, claims, master=True)


_pending_access_router = pending_access.create_router(
    verify_token_dependency=verify_token,
    database_factory=lambda: master_store.database(SQL_CONN_STR),
)
app.include_router(_pending_access_router)
app.include_router(_pending_access_router, prefix='/v1')


app.include_router(
    create_labeling_router(
        verify_token_dependency=verify_token,
        database_factory=lambda: master_store.database(SQL_CONN_STR),
        resolve_master=_resolve_labeling_master,
        issue_recording_url=_issue_labeling_recording_url,
        api_enabled=lambda: LABELING_QUEUE_API_ENABLED,
    )
)

try:
    from interview_live.router import create_interview_live_router
except ImportError:
    from backend.interview_live.router import create_interview_live_router

app.include_router(
    create_interview_live_router(
        sql_conn_str_getter=lambda: SQL_CONN_STR,
        verify_token_dep=verify_token,
        require_session_access_fn=spokesperson_store.require_session_access,
    )
)

