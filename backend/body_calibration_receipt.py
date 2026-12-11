"""Bounded, signed handoff of body calibration aggregates to the SQL writer."""

from base64 import b64decode, urlsafe_b64encode
from dataclasses import asdict, dataclass
from hashlib import sha256
from hmac import compare_digest, digest
from math import isclose
import json
import os
import re
from time import time
from typing import Annotated, Literal, Mapping
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


Zone = Literal["head", "shoulders", "torso"]
Measure = Literal["head.rollRelativeDeg", "head.offsetX", "head.offsetY", "shoulders.rollDeg", "torso.rollDeg"]
MEASURE_UNITS = {
    "head.rollRelativeDeg": "deg",
    "head.offsetX": "shoulder_width",
    "head.offsetY": "shoulder_width",
    "shoulders.rollDeg": "deg",
    "torso.rollDeg": "deg",
}
UnavailableReason = Literal[
    "invalid_image", "not_detected", "out_of_frame", "low_confidence", "insufficient_scale",
    "multiple_people", "insufficient_coverage", "incompatible_extractor",
    "insufficient_temporal_resolution", "framing_not_comparable", "user_excluded",
    "unstable_reference_capture",
]
Fraction = Annotated[float, Field(ge=0, le=1)]
Aggregate = Annotated[float, Field(ge=-360, le=360)]
Fingerprint = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
Version = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9._+-]+$")]

RECEIPT_TTL_SECONDS = 600
MAX_RECEIPT_BYTES = 128 * 1024
RECEIPT_DOMAIN = b"voxready:body-calibration-evaluation:v1\0"
KEY_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,32}")
URLSAFE_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


class _AggregateModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class _Versions(_AggregateModel):
    measurementSchemaVersion: Literal["body-2d-v1"]
    extractorVersion: Version
    modelFingerprint: Fingerprint
    qualityPolicyVersion: Literal["quality-draft-v1"]


def _check_phase(phase, duration_ms):
    if not isclose(phase.coverage, phase.observedMs / duration_ms, rel_tol=0, abs_tol=1e-8):
        raise ValueError("La cobertura no coincide con el tiempo observado.")
    if (phase.sampleCount < 2 and phase.observedMs > 0
            or phase.observedMs > max(0, phase.sampleCount - 1) * 800):
        raise ValueError("El tiempo observado no coincide con la cantidad de muestras.")


class _Comfortable(_AggregateModel):
    median: Aggregate | None
    mad: Annotated[float, Field(ge=0, le=180)] | None
    observedMs: Annotated[int, Field(ge=0, le=10_000)]
    coverage: Fraction
    sampleCount: Annotated[int, Field(ge=0, le=20)]

    @model_validator(mode="after")
    def validate_coverage(self):
        _check_phase(self, 10_000)
        return self


class _Speaking(_AggregateModel):
    median: Aggregate | None
    p05: Aggregate | None
    p95: Aggregate | None
    observedMs: Annotated[int, Field(ge=0, le=25_000)]
    coverage: Fraction
    sampleCount: Annotated[int, Field(ge=0, le=50)]

    @model_validator(mode="after")
    def validate_coverage(self):
        _check_phase(self, 25_000)
        return self


class _Measure(_AggregateModel):
    unit: Literal["deg", "shoulder_width"]
    status: Literal["observed", "unavailable"]
    reason: UnavailableReason | None
    comfortable: _Comfortable | None
    speaking: _Speaking | None
    unavailabilityCounts: dict[UnavailableReason, Annotated[int, Field(ge=1, le=70)]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_phases(self):
        rest, speaking = self.comfortable, self.speaking
        if sum(self.unavailabilityCounts.values()) > 70:
            raise ValueError("Demasiadas muestras no disponibles.")
        if (rest is None) != (speaking is None):
            raise ValueError("Los agregados de ambas fases deben aparecer juntos.")
        if self.status == "observed":
            if (self.reason is not None or rest is None or speaking is None or self.unavailabilityCounts
                    or min(rest.coverage, speaking.coverage) < 0.8
                    or None in (rest.median, rest.mad, speaking.median, speaking.p05, speaking.p95)):
                raise ValueError("La medida observada requiere dos fases válidas.")
            if not speaking.p05 <= speaking.median <= speaking.p95:
                raise ValueError("Los percentiles de habla deben contener la mediana.")
            if self.unit == "shoulder_width" and any(abs(value) > 12 for value in (
                rest.median, rest.mad, speaking.median, speaking.p05, speaking.p95,
            )):
                raise ValueError("Desplazamiento fuera del rango del extractor.")
        elif self.reason is None or (rest is not None and (
            self.reason == "user_excluded" or any(value is not None for value in (
                rest.median, rest.mad, speaking.median, speaking.p05, speaking.p95,
            ))
        )):
            raise ValueError("Las medidas no disponibles solo conservan datos de calidad.")
        return self


class _Point(_AggregateModel):
    x: Fraction
    y: Fraction


class _Framing(_AggregateModel):
    aspectRatio: Annotated[float, Field(gt=0, le=640)]
    shoulderScale: Annotated[float, Field(ge=0.15, le=640)]
    shoulderCenter: _Point
    nose: _Point | None


class ReferenceData(_AggregateModel):
    """Exact aggregate schema for the server's seated reference in T4."""

    captureProtocolVersion: Literal["capture-seated-v1"]
    referencePolicyVersion: Literal["seated-reference-draft-v1"]
    versions: _Versions
    status: Literal["valid", "partial", "unavailable"]
    posture: Literal["seated"]
    excludedZones: list[Zone] = Field(max_length=3)
    measures: dict[Measure, _Measure]
    framing: _Framing | None

    @model_validator(mode="after")
    def validate_measure_set(self):
        if set(self.measures) != MEASURE_UNITS.keys() or len(set(self.excludedZones)) != len(self.excludedZones):
            raise ValueError("Medidas o zonas de referencia inválidas.")
        count = 0
        for name, measure in self.measures.items():
            if (measure.unit != MEASURE_UNITS[name]
                    or (name.split(".")[0] in self.excludedZones) != (measure.reason == "user_excluded")):
                raise ValueError("Unidad o exclusión incompatible con la medida.")
            count += measure.status == "observed"
        expected_status = "valid" if count == len(MEASURE_UNITS) else "partial" if count else "unavailable"
        if self.status != expected_status or (self.framing is not None and (
            count == 0 or "shoulders" in self.excludedZones
            or "head" in self.excludedZones and self.framing.nose is not None
        )):
            raise ValueError("El estado de referencia no coincide con su cobertura.")
        return self


class ReceiptError(ValueError):
    """Invalid or incompatible evaluation receipt."""


class _RecheckMeasure(_AggregateModel):
    status: Literal["observed", "unavailable"]
    reason: UnavailableReason | None
    observedMs: Annotated[int, Field(ge=0, le=25000)]
    coverage: Fraction
    sampleCount: Annotated[int, Field(ge=0, le=50)]

    @model_validator(mode="after")
    def validate_quality(self):
        if self.status == "observed":
            if self.reason is not None or self.coverage < 0.8:
                raise ValueError("La comprobación requiere cobertura suficiente.")
        elif self.reason is None:
            raise ValueError("La comprobación requiere un motivo de exclusión.")
        return self


class RecheckData(_AggregateModel):
    referenceId: str
    referencePolicyVersion: Literal["seated-reference-draft-v1"]
    recheckPolicyVersion: Literal["seated-recheck-draft-v1", "seated-recheck-draft-v2", "seated-recheck-draft-v3"]
    versions: _Versions
    status: Literal["valid", "partial", "unavailable"]
    excludedZones: list[Zone] = Field(max_length=3)
    availableMeasures: list[Measure] = Field(max_length=5)
    framing: _Framing | None
    framingComparable: bool
    measures: dict[Measure, _RecheckMeasure]

    @model_validator(mode="after")
    def validate_measures(self):
        self.referenceId = _canonical_id(self.referenceId)
        if set(self.measures) != set(MEASURE_UNITS) or len(set(self.excludedZones)) != len(self.excludedZones):
            raise ValueError("Zonas o medidas de comprobación inválidas.")
        available = {name for name, measure in self.measures.items() if measure.status == "observed"}
        if set(self.availableMeasures) != available or len(self.availableMeasures) != len(available):
            raise ValueError("La comprobación contiene medidas contradictorias.")
        expected = "valid" if len(available) == 5 else "partial" if available else "unavailable"
        if self.status != expected or (available and (not self.framingComparable or self.framing is None)):
            raise ValueError("La comprobación requiere encuadre comparable.")
        for name, measure in self.measures.items():
            duration = {"seated-recheck-draft-v1": 5000, "seated-recheck-draft-v2": 15000,
                        "seated-recheck-draft-v3": 25000}[self.recheckPolicyVersion]
            _check_phase(measure, duration)
            if measure.observedMs > duration or measure.sampleCount > duration // 500:
                raise ValueError("La calidad no corresponde a la duración de comprobación.")
            if (name.split(".")[0] in self.excludedZones) != (measure.reason == "user_excluded"):
                raise ValueError("La comprobación no respeta las exclusiones.")
        return self


class ReceiptExpired(ReceiptError):
    """A correctly signed receipt for this scope has expired."""


def _canonical_id(value):
    return str(UUID(str(value)))


@dataclass(frozen=True)
class EvaluationScope:
    user_id: str
    client_id: str
    session_id: str
    consent_id: str

    def __post_init__(self):
        for field in ("user_id", "client_id", "session_id", "consent_id"):
            object.__setattr__(self, field, _canonical_id(getattr(self, field)))


@dataclass(frozen=True)
class VerifiedEvaluation:
    scope: EvaluationScope
    capture_id: str
    reference: ReferenceData
    expires_at: int


@dataclass(frozen=True)
class VerifiedRecheck:
    scope: EvaluationScope
    capture_id: str
    reference_id: str
    recheck: RecheckData
    expires_at: int


def _encode_urlsafe(value):
    return urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode_urlsafe(value):
    if not URLSAFE_PATTERN.fullmatch(value):
        raise ReceiptError("Comprobante de evaluación inválido.")
    raw = b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    if _encode_urlsafe(raw) != value:
        raise ReceiptError("Comprobante de evaluación inválido.")
    return raw


class ReceiptCodec:
    """Each deployment uses a dedicated signing key with an explicit rotation ID."""

    def __init__(self, keys: Mapping[str, bytes], active_key_id: str):
        if (not keys or active_key_id not in keys or any(
            not isinstance(key_id, str) or not KEY_ID_PATTERN.fullmatch(key_id)
            or not isinstance(secret, bytes) or len(secret) < 32 for key_id, secret in keys.items()
        )):
            raise ValueError("La firma de evaluaciones no está configurada.")
        self._keys = dict(keys)
        self._active_key_id = active_key_id

    @classmethod
    def from_env(cls):
        try:
            entries = json.loads(os.environ.get("BODY_CALIBRATION_RECEIPT_KEYS", "{}"))
            if not isinstance(entries, dict):
                raise ValueError
            keys = {key: b64decode(secret, validate=True) for key, secret in entries.items()}
            return cls(keys, os.environ.get("BODY_CALIBRATION_RECEIPT_KEY_ID", ""))
        except (TypeError, ValueError):
            raise ValueError("La firma de evaluaciones no está configurada.") from None

    @staticmethod
    def _sign(key, key_id, payload):
        return digest(key, RECEIPT_DOMAIN + key_id.encode("ascii") + b"." + payload.encode("ascii"), sha256)

    def issue(self, scope: EvaluationScope, capture_id: str, reference: ReferenceData, *, now=None) -> str:
        issued_at = int(time()) if now is None else now
        validated = ReferenceData.model_validate(reference.model_dump(mode="json"))
        claims = {"purpose": "calibration", "scope": asdict(scope), "captureId": _canonical_id(capture_id),
                  "iat": issued_at, "exp": issued_at + RECEIPT_TTL_SECONDS,
                  "reference": validated.model_dump(mode="json")}
        return self._issue_claims(claims)

    def issue_recheck(self, scope: EvaluationScope, capture_id: str, recheck: RecheckData, *, now=None) -> str:
        issued_at = int(time()) if now is None else now
        validated = RecheckData.model_validate(recheck.model_dump(mode="json"))
        return self._issue_claims({
            "purpose": "recheck", "scope": asdict(scope), "captureId": _canonical_id(capture_id),
            "iat": issued_at, "exp": issued_at + RECEIPT_TTL_SECONDS,
            "recheck": validated.model_dump(mode="json"),
        })

    def _issue_claims(self, claims):
        payload = _encode_urlsafe(json.dumps(claims, ensure_ascii=True, allow_nan=False, sort_keys=True,
                                            separators=(",", ":")).encode("ascii"))
        key_id = self._active_key_id
        signature = _encode_urlsafe(self._sign(self._keys[key_id], key_id, payload))
        token = f"{key_id}.{payload}.{signature}"
        if len(token) > MAX_RECEIPT_BYTES:
            raise ReceiptError("Comprobante de evaluación demasiado grande.")
        return token

    def verify(self, token: str, scope: EvaluationScope, *, now=None) -> VerifiedEvaluation:
        claims = self._verify_claims(token, scope, "calibration", now=now)
        try:
            return VerifiedEvaluation(scope=scope, capture_id=_canonical_id(claims["captureId"]),
                                      reference=ReferenceData.model_validate(claims["reference"]),
                                      expires_at=claims["exp"])
        except (KeyError, TypeError, ValueError):
            raise ReceiptError("Comprobante de evaluación inválido.") from None

    def verify_recheck(self, token: str, scope: EvaluationScope, *, now=None) -> VerifiedRecheck:
        claims = self._verify_claims(token, scope, "recheck", now=now)
        try:
            recheck = RecheckData.model_validate(claims["recheck"])
            return VerifiedRecheck(scope=scope, capture_id=_canonical_id(claims["captureId"]),
                                   reference_id=recheck.referenceId, recheck=recheck, expires_at=claims["exp"])
        except (KeyError, TypeError, ValueError):
            raise ReceiptError("Comprobante de comprobación inválido.") from None

    def _verify_claims(self, token, scope, purpose, *, now=None):
        current = int(time()) if now is None else now
        try:
            if not isinstance(token, str) or len(token) > MAX_RECEIPT_BYTES:
                raise ValueError
            key_id, payload, encoded_signature = token.split(".")
            key = self._keys.get(key_id)
            if key is None or not URLSAFE_PATTERN.fullmatch(payload) or len(encoded_signature) != 43:
                raise ValueError
            signature = _decode_urlsafe(encoded_signature)
            if not compare_digest(signature, self._sign(key, key_id, payload)):
                raise ValueError

            claims = json.loads(_decode_urlsafe(payload))
            if claims["purpose"] != purpose or claims["scope"] != asdict(scope):
                raise ValueError
            issued_at, expires_at = claims["iat"], claims["exp"]
            if (type(issued_at) is not int or type(expires_at) is not int
                    or not 0 <= issued_at <= current or expires_at != issued_at + RECEIPT_TTL_SECONDS):
                raise ValueError
            if current >= expires_at:
                raise ReceiptExpired("El comprobante de evaluación caducó.")
            return claims
        except ReceiptExpired:
            raise
        except (KeyError, TypeError, ValueError):
            raise ReceiptError("Comprobante de evaluación inválido.") from None
