"""Private, bounded in-memory transport for seated calibration images."""

import asyncio
import base64
import binascii
import json
from hmac import compare_digest
from io import BytesIO
import os
from threading import BoundedSemaphore
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.requests import ClientDisconnect

from .body_reference import ContinuityPolicy, build_reference, check_reference, compare_reference


MAX_BODY_BYTES = 8 * 1024 * 1024
MAX_IMAGE_BYTES = 64 * 1024
MAX_IMAGE_BASE64_CHARS = 4 * ((MAX_IMAGE_BYTES + 2) // 3)
MAX_DECODED_BYTES = 5 * 1024 * 1024
MAX_JPEG_SIDE = 640
MAX_JPEG_PIXELS = 307_200
MAX_CAPTURE_SAMPLES = 80
TOKEN_HEADER = "X-VoxReady-Body-Token"
NO_STORE = {"Cache-Control": "no-store"}


class _CaptureSample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    phase: Literal["comfortable", "speaking", "recheck"]
    sequenceNo: int = Field(ge=0, lt=70)
    timestampMs: int = Field(ge=0, lt=35_000)
    jpegBase64: str = Field(min_length=1)


class _CaptureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    purpose: Literal["calibration"]
    captureId: UUID
    captureProtocolVersion: Literal["capture-seated-v1"]
    excludedZones: list[Literal["head", "shoulders", "torso"]] = Field(default_factory=list, max_length=3)
    samples: list[_CaptureSample] = Field(min_length=1, max_length=MAX_CAPTURE_SAMPLES)


class _RecheckRequest(_CaptureRequest):
    purpose: Literal["recheck"]
    captureProtocolVersion: Literal["capture-seated-v1", "capture-seated-recheck-v2", "capture-seated-recheck-v3"]
    referenceId: UUID
    reference: dict
    samples: list[_CaptureSample] = Field(min_length=1, max_length=50)


class _InterviewSample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sequenceNo: int = Field(ge=0, le=2147483647)
    timestampMs: int = Field(ge=0, le=86400000)
    jpegBase64: str = Field(min_length=1)


class _InterviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    measurementProtocolVersion: Literal["interview-body-v1"]
    samples: list[_InterviewSample] = Field(min_length=1, max_length=80)


class _ComparisonPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    version: Literal["continuity-draft-v1"]
    noiseFloors: dict[str, float]
    maxGapMs: int = Field(default=1500, ge=1, le=10000)
    minEventMs: int = Field(default=3000, ge=1, le=60000)
    minCoverage: float = Field(default=0.7, gt=0, le=1)
    minObservedMs: int = Field(default=5000, ge=1, le=86400000)


class _ComparisonFrame(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    sequenceNo: int = Field(ge=0, le=2147483647)
    timestampMs: int = Field(ge=0, le=86400000)
    decoded: bool
    poseDetected: bool
    detectedPoseCount: int = Field(ge=0, le=2)
    framing: dict | None
    measures: dict
    imageSize: dict[str, int] | None = None


class _ComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    reference: dict | None
    versions: dict[str, str]
    policy: _ComparisonPolicy
    videoWindow: list[int] = Field(min_length=2, max_length=2)
    turns: dict[str, list[int]] = Field(default_factory=dict, max_length=1000)
    excludedZones: list[Literal["head", "shoulders", "torso"]] = Field(default_factory=list, max_length=3)
    frames: list[_ComparisonFrame] = Field(max_length=30000)


def _error(status, detail, headers=None):
    return HTTPException(status, detail, headers={**NO_STORE, **(headers or {})})


async def read_limited_json(request: Request) -> bytearray:
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    encoding = request.headers.get("content-encoding", "identity").strip().lower()
    if content_type != "application/json" or encoding != "identity":
        raise _error(415, "La captura requiere JSON sin compresión de transporte.")

    size = request.headers.get("content-length")
    if size is not None:
        if not size.isascii() or not size.isdecimal():
            raise _error(422, "Longitud de captura inválida.")
        if len(size) > len(str(MAX_BODY_BYTES)) or int(size) > MAX_BODY_BYTES:
            raise _error(413, "La captura excede el tamaño permitido.")

    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(chunk) > MAX_BODY_BYTES - len(body):
                raise _error(413, "La captura excede el tamaño permitido.")
            body.extend(chunk)
    except ClientDisconnect:
        raise _error(400, "La captura se interrumpió.") from None
    return body


def _read_jpeg(sample: _CaptureSample) -> bytes:
    if len(sample.jpegBase64) > MAX_IMAGE_BASE64_CHARS:
        raise _error(413, "El fotograma excede el tamaño permitido.")
    try:
        jpeg = base64.b64decode(sample.jpegBase64, validate=True)
    except (ValueError, binascii.Error):
        raise _error(422, "El fotograma debe ser JPEG en base64.") from None
    if len(jpeg) > MAX_IMAGE_BYTES:
        raise _error(413, "El fotograma excede el tamaño permitido.")
    try:
        # Inspect the header before passing compressed bytes to the decoder.
        with Image.open(BytesIO(jpeg), formats=["JPEG"]) as image:
            width, height = image.size
    except Image.DecompressionBombError:
        raise _error(413, "El fotograma excede las dimensiones permitidas.") from None
    except (OSError, ValueError, SyntaxError):
        raise _error(422, "El fotograma no contiene un JPEG válido.") from None
    if max(width, height) > MAX_JPEG_SIDE or width * height > MAX_JPEG_PIXELS:
        raise _error(413, "El fotograma excede las dimensiones permitidas.")
    return jpeg


def _measure_frames(samples, extractor):
    bytes_seen = 0
    for sample in samples:
        jpeg = _read_jpeg(sample)
        bytes_seen += len(jpeg)
        if bytes_seen > MAX_DECODED_BYTES:
            raise _error(413, "La captura excede el tamaño permitido.")
        frame = extractor.process_frame(jpeg, sample.timestampMs)
        if not frame["decoded"]:
            raise _error(422, "El fotograma no contiene un JPEG válido.")
        yield dict(frame, phase=sample.phase, sequenceNo=sample.sequenceNo)


def evaluate_capture(body, extractor):
    try:
        purpose = json.loads(body).get("purpose")
        model = _RecheckRequest if purpose == "recheck" else _CaptureRequest
        capture = model.model_validate_json(body)
    except (AttributeError, ValueError, ValidationError):
        raise _error(422, "El formato de la captura no es válido.") from None
    if len(capture.excludedZones) != len(set(capture.excludedZones)):
        raise _error(422, "Las exclusiones de zonas no deben repetirse.")

    try:
        if isinstance(capture, _RecheckRequest):
            recheck = check_reference(
                capture.reference, _measure_frames(capture.samples, extractor),
                reference_id=str(capture.referenceId), versions=extractor.versions,
                excluded_zones=capture.excludedZones,
                capture_protocol=capture.captureProtocolVersion,
            )
            return {"captureId": str(capture.captureId), "recheck": recheck}
        reference = build_reference(
            _measure_frames(capture.samples, extractor),
            versions=extractor.versions,
            excluded_zones=capture.excludedZones,
        )
    except (KeyError, TypeError, ValueError):
        raise _error(422, "La secuencia de captura no es válida.") from None
    return {"captureId": str(capture.captureId), "reference": reference}


def measure_interview(body, extractor):
    try:
        request = _InterviewRequest.model_validate_json(body)
    except ValidationError:
        raise _error(422, "El lote de medición corporal no es válido.") from None
    previous_time = previous_sequence = -1
    # Validate the complete order before any native inference.
    for sample in request.samples:
        if sample.timestampMs <= previous_time or sample.sequenceNo <= previous_sequence:
            raise _error(422, "Los tiempos y secuencias deben crecer sin repetirse.")
        previous_time, previous_sequence = sample.timestampMs, sample.sequenceNo
    frames = []
    bytes_seen = 0
    for sample in request.samples:
        jpeg = _read_jpeg(sample)
        bytes_seen += len(jpeg)
        if bytes_seen > MAX_DECODED_BYTES:
            raise _error(413, "El lote corporal excede el tamaño permitido.")
        measured = extractor.process_frame(jpeg, sample.timestampMs)
        with Image.open(BytesIO(jpeg), formats=["JPEG"]) as image:
            width, height = image.size
        frames.append({
            "sequenceNo": sample.sequenceNo, "timestampMs": sample.timestampMs,
            "decoded": measured["decoded"], "poseDetected": measured.get("poseDetected", False),
            "detectedPoseCount": measured.get("detectedPoseCount", 0),
            "framing": measured.get("framing"), "measures": measured["measures"],
            "imageSize": {"width": width, "height": height},
        })
    return {"measurementProtocolVersion": "interview-body-v1", "versions": extractor.versions, "frames": frames}


def evaluate_comparison(body):
    try:
        request = _ComparisonRequest.model_validate_json(body)
        policy = request.policy
        frames = [frame.model_dump() for frame in request.frames]
        previous = previous_time = -1
        for frame in frames:
            if (frame["sequenceNo"] <= previous or frame["timestampMs"] <= previous_time
                    or not request.videoWindow[0] <= frame["timestampMs"] <= request.videoWindow[1]):
                raise ValueError
            previous, previous_time = frame["sequenceNo"], frame["timestampMs"]
        return compare_reference(
            request.reference, frames, versions=request.versions,
            policy=ContinuityPolicy(policy.version, policy.noiseFloors, policy.maxGapMs,
                                    policy.minEventMs, policy.minCoverage, policy.minObservedMs),
            video_window=tuple(request.videoWindow),
            turns={key: tuple(value) for key, value in request.turns.items()},
            excluded_zones=request.excludedZones,
        )
    except (ValidationError, KeyError, TypeError, ValueError):
        raise _error(422, "La comparación corporal no cumple el contrato.") from None


def create_body_calibration_router() -> APIRouter:
    router = APIRouter()
    token = os.getenv("BODY_CALIBRATION_VISION_TOKEN", "")
    model_path = os.getenv("BODY_CALIBRATION_POSE_MODEL", "").strip()
    enabled = len(token) >= 32 and token.isascii() and all(33 <= ord(char) <= 126 for char in token) and bool(model_path)
    gate = BoundedSemaphore(1)
    extractor = None

    def evaluate(body, operation="calibration"):
        nonlocal extractor
        if operation == "comparison":
            return evaluate_comparison(body)
        if extractor is None:
            from .body_extractor import BodyMeasurementExtractor

            extractor = BodyMeasurementExtractor(model_path)
        return measure_interview(body, extractor) if operation == "interview" else evaluate_capture(body, extractor)

    def release_evaluation(job):
        gate.release()
        if not job.cancelled():
            job.exception()

    @router.post("/internal/body-calibration/evaluations", include_in_schema=False)
    async def calibration_evaluation(request: Request):
        return await run_evaluation(request, "calibration")

    @router.post("/internal/body-interview/measurements", include_in_schema=False)
    async def interview_measurements(request: Request):
        return await run_evaluation(request, "interview")

    @router.post("/internal/body-analysis/comparisons", include_in_schema=False)
    async def body_comparisons(request: Request):
        return await run_evaluation(request, "comparison")

    async def run_evaluation(request: Request, operation):
        if not enabled:
            raise _error(404, "Evaluación corporal no disponible.")
        supplied = request.headers.get(TOKEN_HEADER, "")
        if not compare_digest(supplied.encode("utf-8"), token.encode("ascii")):
            raise _error(403, "Acceso a evaluación corporal denegado.")
        if not gate.acquire(blocking=False):
            raise _error(429, "Evaluación corporal ocupada.", {"Retry-After": "2"})

        job = None
        try:
            async with asyncio.timeout(45):
                body = await read_limited_json(request)
            job = asyncio.create_task(run_in_threadpool(evaluate, body, operation))
            job.add_done_callback(release_evaluation)
            # Keep the slot occupied until native inference exits if the caller disconnects.
            result = await asyncio.shield(job)
        except HTTPException:
            raise
        except TimeoutError:
            raise _error(408, "La recepción de la captura tardó demasiado.") from None
        except Exception:
            raise _error(503, "El servicio de medición corporal no está disponible.") from None
        finally:
            if job is None:
                gate.release()
        return JSONResponse(result, headers=NO_STORE)

    return router
