"""Loopback-only test application for real body calibration APIs and SQL storage."""

import argparse
from contextlib import asynccontextmanager
from hmac import compare_digest
import json
import os
from pathlib import Path
import re
import secrets
import sys
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool
import pyodbc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import body_calibration_api
import body_calibration_migration
import body_calibration_store
import master_topics

DEMO_USER = "10101010-1010-4010-8010-101010101010"
DEMO_COMPANY = "20202020-2020-4020-8020-202020202020"
NO_STORE = {"Cache-Control": "no-store"}


def _connect_address():
    port = os.environ.get("BODY_TEST_SQL_PORT", "")
    password = os.environ.get("BODY_TEST_SQL_PASSWORD", "")
    if (not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535
            or not password or any(char in password for char in ";{}")):
        raise RuntimeError("Define un puerto SQL local y una contraseña de pruebas válidos.")
    return (f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER=127.0.0.1,{port};"
            f"UID=sa;PWD={password};TrustServerCertificate=yes")


def prepare_database():
    name = os.environ.get("BODY_LOCAL_DATABASE") or f"VoxReadyBodyDemo_{uuid4().hex}"
    if not re.fullmatch(r"VoxReadyBodyDemo_[A-Za-z0-9_]{1,64}", name):
        raise RuntimeError("La base de prueba debe usar el prefijo VoxReadyBodyDemo_.")
    address = _connect_address()
    with pyodbc.connect(address, autocommit=True, timeout=5) as admin:
        exists = admin.execute("SELECT DB_ID(?)", name).fetchone()[0]
        if exists is None:
            admin.execute(f"CREATE DATABASE [{name}]")
    dsn = f"{address};DATABASE={name}"
    with master_topics.database(dsn) as cursor:
        if cursor.execute("SELECT DB_NAME()").fetchone()[0] != name:
            raise RuntimeError("La conexión de la prueba apunta a otra base.")
        cursor.execute("""
            IF OBJECT_ID(N'dbo.client',N'U') IS NULL
                CREATE TABLE dbo.client(id UNIQUEIDENTIFIER PRIMARY KEY,status NVARCHAR(20),is_deleted BIT);
            IF OBJECT_ID(N'dbo.app_user',N'U') IS NULL
                CREATE TABLE dbo.app_user(id UNIQUEIDENTIFIER PRIMARY KEY,client_id UNIQUEIDENTIFIER,
                    role NVARCHAR(30),is_deleted BIT,account_status NVARCHAR(20),email NVARCHAR(128));
            IF OBJECT_ID(N'dbo.session',N'U') IS NULL
                CREATE TABLE dbo.[session](id UNIQUEIDENTIFIER PRIMARY KEY,user_id UNIQUEIDENTIFIER,
                    client_id UNIQUEIDENTIFIER,scenario_id UNIQUEIDENTIFIER,status NVARCHAR(20),
                    external_session_id NVARCHAR(128),is_deleted BIT);
            IF OBJECT_ID(N'dbo.retention_policy',N'U') IS NULL
                CREATE TABLE dbo.retention_policy(client_id UNIQUEIDENTIFIER,version_label NVARCHAR(64),
                    keep NVARCHAR(32),term_days INT,is_current BIT,effective_from DATETIME2);
        """)
        body_calibration_migration.migrate(cursor)
        body_calibration_migration.verify(cursor)
        if not cursor.execute("SELECT 1 FROM dbo.client WHERE id=?", DEMO_COMPANY).fetchone():
            cursor.execute("INSERT dbo.client VALUES(?,'active',0)", DEMO_COMPANY)
        if not cursor.execute("SELECT 1 FROM dbo.app_user WHERE id=?", DEMO_USER).fetchone():
            cursor.execute("INSERT dbo.app_user VALUES(?,?,'spokesperson',0,'active',NULL)", DEMO_USER, DEMO_COMPANY)
    return name, dsn


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: StrictBool


def create_app(port=8766):
    bearer = secrets.token_urlsafe(32)
    script_nonce = secrets.token_urlsafe(24)
    database = {"name": None, "dsn": None}
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @asynccontextmanager
    async def lifespan(app):
        # This app intentionally uses its single synthetic account, independent of Entra.
        os.environ["VOXREADY_ENTRA_IDENTITY_ENABLED"] = "false"
        database["name"], database["dsn"] = prepare_database()
        print(f"Prueba local preparada en http://127.0.0.1:{port}", flush=True)
        print(f"Base aislada: {database['name']}", flush=True)
        yield

    app = FastAPI(title="VoxReady · prueba local de referencia corporal", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def loopback_only(request: Request, call_next):
        if request.headers.get("host", "").lower() not in hosts:
            return JSONResponse({"detail": "Host local requerido."}, status_code=403, headers=NO_STORE)
        origin = request.headers.get("origin")
        if origin is not None and origin not in {f"http://{host}" for host in hosts}:
            return JSONResponse({"detail": "Origen local requerido."}, status_code=403, headers=NO_STORE)
        response = await call_next(request)
        response.headers.update(NO_STORE)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; script-src 'nonce-{script_nonce}'; style-src 'unsafe-inline'; "
            "img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        response.headers["Permissions-Policy"] = "camera=(self), microphone=()"
        return response

    def verify(authorization: str | None = Header(None)):
        supplied = authorization or ""
        if not compare_digest(supplied.encode("utf-8"), f"Bearer {bearer}".encode("utf-8")):
            raise HTTPException(401, "Acceso de prueba requerido.")
        return {"oid": DEMO_USER}

    app.include_router(body_calibration_api.create_body_calibration_router(
        verify_token=verify, connection_string=lambda: database["dsn"],
    ))

    @app.get("/", response_class=HTMLResponse)
    def home():
        html = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
        return html.replace("__LOCAL_CONFIG__", json.dumps({"bearer": bearer})).replace("__SCRIPT_NONCE__", script_nonce)

    @app.get("/health")
    def health():
        return {"status": "ok", "database": database["name"], "purpose": "local-body-calibration"}

    @app.post("/local/sessions")
    def new_session(user=Depends(verify)):
        session_id = str(uuid4())
        with master_topics.database(database["dsn"]) as cursor:
            cursor.execute("""INSERT INTO dbo.[session]
                (id,user_id,client_id,scenario_id,status,external_session_id,is_deleted,body_calibration_contract_version)
                VALUES(?,?,?,?,'created',?,0,'body-reference-v1')""",
                session_id, user["oid"], DEMO_COMPANY, str(uuid4()), session_id)
        return {"sessionId": session_id}

    @app.post("/local/sessions/{session_id}/consent")
    def consent(session_id: UUID, payload: Consent, user=Depends(verify)):
        if not payload.accepted:
            raise HTTPException(422, "Acepta el aviso antes de capturar imágenes.")
        return body_calibration_store.record_consent(database["dsn"], user, str(session_id),
            policy_version="1.0", notice_version=body_calibration_store.NOTICE_VERSION)

    return app


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("El puerto debe estar entre 1024 y 65535.")
    uvicorn.run(create_app(args.port), host="127.0.0.1", port=args.port, access_log=False)
