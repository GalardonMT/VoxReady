"""Private account reads and the authorized, memory-only calibration boundary."""

import asyncio
import json
import logging
import os
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

import body_calibration_store as store
from body_calibration_receipt import (
    RECEIPT_TTL_SECONDS, MAX_RECEIPT_BYTES, ReceiptCodec, ReceiptError, ReceiptExpired,
    RecheckData, ReferenceData,
)


MAX_REQUEST_BYTES = 8 * 1024 * 1024
MAX_RESPONSE_BYTES = 64 * 1024
REQUEST_TIMEOUT = 45
PRIVATE_HEADERS = {"Cache-Control": "no-store"}
logger = logging.getLogger(__name__)


def enabled():
    return os.getenv("BODY_CALIBRATION_ENABLED", "").lower() in ("1", "true")


def _error(status, code, title, headers=None):
    return HTTPException(status, {"code": code, "message": title}, headers=headers)


def _problem(error):
    detail = error.detail
    code = detail.get("code", "BODY_REQUEST_FAILED") if isinstance(detail, dict) else "BODY_REQUEST_FAILED"
    title = detail.get("message", "No se pudo completar la solicitud.") if isinstance(detail, dict) else detail
    return JSONResponse({"type": "about:blank", "title": title, "status": error.status_code, "code": code},
                        status_code=error.status_code, media_type="application/problem+json",
                        headers={**(error.headers or {}), **PRIVATE_HEADERS})


def _settings():
    if not enabled():
        raise _error(404, "BODY_CALIBRATION_DISABLED", "La calibración corporal no está disponible.")
    url = os.getenv("BODY_CALIBRATION_VISION_URL", "").strip().rstrip("/")
    token = os.getenv("BODY_CALIBRATION_VISION_TOKEN", "")
    try:
        parts = urlsplit(url)
        local = parts.scheme == "http" and parts.hostname in {"127.0.0.1", "localhost", "::1"}
        if (not (parts.scheme == "https" or local) or not parts.hostname or parts.path
                or parts.query or parts.fragment or parts.username is not None or parts.password is not None
                or len(token) < 32 or not token.isascii() or any(not 33 <= ord(c) <= 126 for c in token)):
            raise ValueError
        codec = ReceiptCodec.from_env()
    except ValueError:
        raise _error(503, "BODY_CALIBRATION_UNAVAILABLE", "La calibración corporal no está configurada.") from None
    return url, token, codec


def _check_headers(request):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    encoding = request.headers.get("content-encoding", "identity").strip().lower()
    if content_type != "application/json" or encoding != "identity":
        raise _error(415, "BODY_CAPTURE_FORMAT", "La captura debe enviarse como JSON sin compresión.")
    size = request.headers.get("content-length")
    if size is not None and (not size.isascii() or not size.isdecimal()):
        raise _error(422, "BODY_CAPTURE_FORMAT", "El tamaño de la captura no es válido.")
    if size is not None and (len(size) > 10 or int(size) > MAX_REQUEST_BYTES):
        raise _error(413, "BODY_CAPTURE_TOO_LARGE", "La captura supera el tamaño permitido.")


async def _read_bounded(request):
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_REQUEST_BYTES:
                raise _error(413, "BODY_CAPTURE_TOO_LARGE", "La captura supera el tamaño permitido.")
            body.extend(chunk)
    except ClientDisconnect:
        raise _error(400, "BODY_CAPTURE_INTERRUPTED", "No se recibió la captura completa.") from None
    return bytes(body)


async def _evaluate(url, token, capture):
    try:
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=REQUEST_TIMEOUT) as client:
            async with client.stream("POST", f"{url}/internal/body-calibration/evaluations", content=capture,
                                     headers={"Content-Type": "application/json", "Accept-Encoding": "identity",
                                              "X-VoxReady-Body-Token": token}) as response:
                if response.status_code in (413, 415, 422):
                    raise _error(response.status_code, "BODY_CAPTURE_REJECTED", "La captura no cumple el protocolo.")
                if response.status_code == 429:
                    raise _error(429, "BODY_CAPTURE_BUSY", "El servicio de visión está ocupado.", {"Retry-After": "5"})
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity").strip().lower() != "identity":
                    raise ValueError
                payload = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=8192):
                    if len(payload) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise ValueError
                    payload.extend(chunk)
                result = json.loads(payload)
                if type(result) is not dict or set(result) not in ({"captureId", "reference"}, {"captureId", "recheck"}):
                    raise ValueError
                data = (ReferenceData.model_validate(result["reference"]) if "reference" in result
                        else RecheckData.model_validate(result["recheck"]))
                return str(UUID(result["captureId"])), data
    except httpx.TimeoutException:
        raise _error(504, "BODY_CAPTURE_TIMEOUT", "La captura tardó demasiado. Vuelve a intentarlo.") from None
    except (TypeError, AttributeError, RecursionError, ValueError, httpx.HTTPError):
        raise _error(503, "BODY_CALIBRATION_UNAVAILABLE", "El servicio de visión no pudo evaluar la captura.") from None


def create_body_calibration_router(*, verify_token, connection_string):
    router = APIRouter(prefix="/v1", tags=["body-calibration"])

    @router.get("/me/body-baselines/current")
    def get_current(user: dict = Depends(verify_token)):
        try:
            return JSONResponse(store.current_reference(connection_string(), user), headers=PRIVATE_HEADERS)
        except HTTPException as error:
            return _problem(error)

    @router.get("/me/body-baselines")
    def get_history(user: dict = Depends(verify_token), cursor: int | None = Query(None, ge=1, le=2147483647),
                    pageSize: int = Query(10, ge=1, le=50)):
        try:
            return JSONResponse(store.history(connection_string(), user, before=cursor, page_size=pageSize),
                                headers=PRIVATE_HEADERS)
        except HTTPException as error:
            return _problem(error)

    @router.post("/sessions/{session_id}/body-calibration/evaluations")
    async def evaluate_capture(session_id: str, request: Request, user: dict = Depends(verify_token)):
        try:
            url, token, codec = _settings()
            _check_headers(request)
            sql = connection_string()
            scope, lease_id = await run_in_threadpool(store.acquire_capture, sql, user, session_id)
            try:
                capture = await asyncio.wait_for(_read_bounded(request), REQUEST_TIMEOUT)
                current_scope = await run_in_threadpool(store.authorize_capture, sql, user, session_id, lease_id)
                if current_scope != scope:
                    raise _error(409, "CONSENT_REQUIRED", "El consentimiento de calibración cambió.")
                try:
                    requested = json.loads(capture)
                    if type(requested) is not dict:
                        raise ValueError
                    purpose = requested.get("purpose", "calibration")
                    if purpose == "recheck":
                        if "reference" in requested:
                            raise ValueError
                        baseline = await run_in_threadpool(
                            store.reference_for_recheck, sql, user, session_id, str(UUID(requested["referenceId"])),
                        )
                        requested["reference"] = {key: value for key, value in baseline.items()
                                                  if key not in {"id", "revision", "createdAt"}}
                        capture = json.dumps(requested, separators=(",", ":")).encode("utf-8")
                    elif purpose != "calibration":
                        raise ValueError
                except (TypeError, KeyError, ValueError, RecursionError):
                    raise _error(422, "BODY_CAPTURE_FORMAT", "El formato de captura no es válido.") from None
                capture_id, reference = await asyncio.wait_for(_evaluate(url, token, capture), REQUEST_TIMEOUT)
                del capture
                if (purpose == "recheck") != isinstance(reference, RecheckData):
                    raise _error(503, "BODY_CALIBRATION_UNAVAILABLE", "La respuesta no corresponde a la captura.")
                current_scope = await run_in_threadpool(store.authorize_capture, sql, user, session_id, lease_id)
                if current_scope != scope:
                    raise _error(409, "CONSENT_REQUIRED", "El consentimiento de calibración cambió.")
                receipt = None
                expires_at = None
                if reference.status != "unavailable":
                    now = int(time.time())
                    receipt = (codec.issue_recheck(scope, capture_id, reference, now=now) if purpose == "recheck"
                               else codec.issue(scope, capture_id, reference, now=now))
                    expires_at = datetime.fromtimestamp(now + RECEIPT_TTL_SECONDS, tz=timezone.utc).isoformat()
                return JSONResponse({"captureId": capture_id, **reference.model_dump(mode="json"),
                                     "purpose": purpose, "evaluationReceipt": receipt, "expiresAt": expires_at},
                                    headers=PRIVATE_HEADERS)
            finally:
                try:
                    await run_in_threadpool(store.release_capture, sql, scope, lease_id)
                except HTTPException:
                    logger.warning("No se pudo liberar el turno de calibración. Caducará automáticamente.")
        except TimeoutError:
            return _problem(_error(504, "BODY_CAPTURE_TIMEOUT", "La captura tardó demasiado. Vuelve a intentarlo."))
        except ReceiptError:
            return _problem(_error(503, "BODY_CALIBRATION_UNAVAILABLE", "No se pudo confirmar la evaluación de la captura."))
        except HTTPException as error:
            return _problem(error)

    @router.get("/sessions/{session_id}/body-reference")
    def get_binding(session_id: str, user: dict = Depends(verify_token)):
        try:
            return JSONResponse(store.get_binding(connection_string(), user, session_id), headers=PRIVATE_HEADERS)
        except HTTPException as error:
            return _problem(error)

    @router.put("/sessions/{session_id}/body-reference")
    async def confirm_binding(session_id: str, request: Request, user: dict = Depends(verify_token)):
        try:
            if not enabled():
                raise _error(404, "BODY_CALIBRATION_DISABLED", "La calibración corporal no está disponible.")
            _check_headers(request)
            key = request.headers.get("Idempotency-Key", "")
            try:
                key = str(UUID(key))
            except ValueError:
                raise _error(422, "BODY_CONFIRMATION_FORMAT", "Se requiere una clave de confirmación UUID.") from None
            body = bytearray()
            async with asyncio.timeout(15):
                async for chunk in request.stream():
                    if len(body) + len(chunk) > MAX_RECEIPT_BYTES + 4096:
                        raise _error(413, "BODY_CONFIRMATION_TOO_LARGE", "La confirmación supera el tamaño permitido.")
                    body.extend(chunk)
            try:
                payload = json.loads(body)
            except (ValueError, RecursionError):
                raise _error(422, "BODY_CONFIRMATION_FORMAT", "La confirmación no es válida.") from None
            # unavailable and idempotent recovery can work while vision or signing configuration is unavailable.
            class DeferredCodec:
                def verify(self, *args, **kwargs):
                    return ReceiptCodec.from_env().verify(*args, **kwargs)

                def verify_recheck(self, *args, **kwargs):
                    return ReceiptCodec.from_env().verify_recheck(*args, **kwargs)

            binding = await run_in_threadpool(store.confirm_binding, connection_string(), user, session_id,
                                              payload, key, DeferredCodec())
            return JSONResponse(binding, headers=PRIVATE_HEADERS)
        except ReceiptExpired:
            return _problem(_error(409, "EVALUATION_EXPIRED", "El comprobante caducó. Repite la comprobación."))
        except ReceiptError:
            return _problem(_error(422, "BODY_RECEIPT_INVALID", "El comprobante no es válido para esta sesión."))
        except ValueError:
            return _problem(_error(503, "BODY_CALIBRATION_UNAVAILABLE", "La firma de referencias no está configurada."))
        except (TimeoutError, ClientDisconnect):
            return _problem(_error(408, "BODY_CONFIRMATION_INTERRUPTED", "La confirmación se interrumpió. Vuelve a consultar la sesión."))
        except HTTPException as error:
            return _problem(error)

    return router
