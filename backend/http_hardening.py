"""HTTP hardening and in-memory sliding-window rate limiting (HRD-1).

Implemented as pure ASGI middlewares so StreamingResponse, FileResponse,
and multipart uploads work without body-buffering side effects.
"""

from __future__ import annotations

import asyncio
from collections import deque
import hashlib
import json
import math
import os
import re
import time
from typing import Callable

from starlette.types import ASGIApp, Message, Receive, Scope, Send


DEFAULT_MAX_JSON_BODY_BYTES = 1_048_576  # 1 MiB
MAX_BODY_CALIBRATION_BYTES = 8 * 1024 * 1024
DEFAULT_WINDOW_SECONDS = 60
DEFAULT_LIMIT_AI = 20
DEFAULT_LIMIT_WRITE = 30
DEFAULT_LIMIT_READ = 120
MAX_TRACKED_KEYS = 10_000

PROD_VERCEL_PREVIEW_REGEX = r"^https://vox-ready(-[a-z0-9-]+)?\.vercel\.app$"
DEV_ORIGIN_REGEX = (
    r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
    r"|^https://vox-ready(-[a-z0-9-]+)?\.vercel\.app$"
)
DEV_LOCAL_ORIGINS = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)

_AI_PATH_RE = re.compile(
    r"^/(?:v1/)?(?:api/)?(?:interview-live/sessions/[^/]+/turns|sessions/[^/]+/finish)/?$"
)
_MEDIA_UPLOAD_PATH_RE = re.compile(
    r"^/(?:v1/)?(?:api/)?(?:"
    r"interview-live/sessions/[^/]+/turns|"
    r"master/microlessons/[^/]+/video|"
    r"sessions/[^/]+/mock-upload"
    r")/?$"
)
_BODY_CALIBRATION_PATH_RE = re.compile(
    r"^/(?:v1/)?(?:api/)?sessions/[^/]+/body-calibration/evaluations/?$"
)
_EXEMPT_RATE_LIMIT_PATHS = frozenset({"/health", "/v1/health", "/api/health"})


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return max(minimum, value)


def is_production_env() -> bool:
    return os.getenv("ENVIRONMENT", "production").strip().lower() != "development"


def resolve_cors_config() -> tuple[list[str], str | None]:
    """Return (allow_origins, allow_origin_regex) scoped to environment."""
    origins: list[str] = []
    if not is_production_env():
        origins.extend(DEV_LOCAL_ORIGINS)
    env_origins = os.getenv("CORS_ORIGINS", "")
    if env_origins:
        origins.extend(o.strip() for o in env_origins.split(",") if o.strip())
    deduped = list(dict.fromkeys(origins))

    explicit_regex = os.getenv("CORS_ORIGIN_REGEX")
    if explicit_regex is not None:
        cleaned = explicit_regex.strip()
        return deduped, (cleaned or None)

    return deduped, (PROD_VERCEL_PREVIEW_REGEX if is_production_env() else DEV_ORIGIN_REGEX)


def resolve_api_docs_urls() -> dict[str, str | None]:
    """Keep OpenAPI/Swagger open by default; allow disabling via ENABLE_API_DOCS=false."""
    if not _env_bool("ENABLE_API_DOCS", True):
        return {"docs_url": None, "redoc_url": None, "openapi_url": None}
    return {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}


def _get_header(scope: Scope, name: bytes) -> str:
    target = name.lower()
    for k, v in scope.get("headers") or ():
        if k.lower() == target:
            return v.decode("latin-1").strip()
    return ""


async def _send_problem(
    send: Send,
    *,
    status: int,
    title: str,
    detail: str,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    body = json.dumps(
        {
            "type": "about:blank",
            "title": title,
            "status": status,
            "detail": detail,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/problem+json"),
        (b"content-length", str(len(body)).encode("ascii")),
        (b"cache-control", b"no-store"),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body, "more_body": False})


class SecurityHeadersMiddleware:
    """Adds baseline HTTP security headers to every HTTP response."""

    def __init__(self, app: ASGIApp, *, enable_hsts: bool | None = None) -> None:
        self.app = app
        self.enable_hsts = is_production_env() if enable_hsts is None else bool(enable_hsts)
        self._defaults: list[tuple[bytes, bytes]] = [
            (b"x-content-type-options", b"nosniff"),
            (b"x-frame-options", b"DENY"),
            (b"referrer-policy", b"no-referrer"),
            (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
        ]
        if self.enable_hsts:
            self._defaults.append(
                (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
            )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or ())
                existing = {k.lower() for k, _ in headers}
                for key, value in self._defaults:
                    if key not in existing:
                        headers.append((key, value))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class _BodyTooLargeError(Exception):
    pass


class BodySizeLimitMiddleware:
    """Rejects oversized non-multimedia request bodies with 413 Payload Too Large."""

    def __init__(self, app: ASGIApp, *, max_bytes: int | None = None) -> None:
        self.app = app
        self.max_bytes = (
            _env_int("HTTP_MAX_JSON_BODY_BYTES", DEFAULT_MAX_JSON_BODY_BYTES)
            if max_bytes is None
            else max(1, int(max_bytes))
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = (scope.get("method") or "GET").upper()
        path = scope.get("path") or ""
        if method not in {"POST", "PUT", "PATCH"} or _MEDIA_UPLOAD_PATH_RE.match(path):
            await self.app(scope, receive, send)
            return
        max_bytes = MAX_BODY_CALIBRATION_BYTES if _BODY_CALIBRATION_PATH_RE.match(path) else self.max_bytes

        content_length_raw = _get_header(scope, b"content-length")
        if content_length_raw:
            try:
                content_length = int(content_length_raw)
            except ValueError:
                content_length = 0
            if content_length > max_bytes:
                await _send_problem(
                    send,
                    status=413,
                    title="payload_too_large",
                    detail=f"El cuerpo de la solicitud excede el límite permitido de {max_bytes} bytes.",
                )
                return

        received_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message.get("type") == "http.request":
                chunk = message.get("body") or b""
                received_bytes += len(chunk)
                if received_bytes > max_bytes:
                    raise _BodyTooLargeError()
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLargeError:
            if not response_started:
                await _send_problem(
                    send,
                    status=413,
                    title="payload_too_large",
                    detail=f"El cuerpo de la solicitud excede el límite permitido de {max_bytes} bytes.",
                )


class SlidingWindowRateLimiter:
    """Async-safe in-memory sliding-window rate limiter with bounded memory."""

    def __init__(
        self,
        *,
        window_seconds: int = DEFAULT_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = MAX_TRACKED_KEYS,
    ) -> None:
        self.window_seconds = max(1, int(window_seconds))
        self._clock = clock
        self._max_keys = max(100, int(max_keys))
        self._buckets: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def check(self, key: str, limit: int) -> tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        now = self._clock()
        cutoff = now - self.window_seconds
        async with self._lock:
            if len(self._buckets) >= self._max_keys and key not in self._buckets:
                self._prune(cutoff)
            timestamps = self._buckets.get(key)
            if timestamps is None:
                timestamps = deque()
                self._buckets[key] = timestamps
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()
            if len(timestamps) >= limit:
                oldest = timestamps[0]
                retry_after = max(1, int(math.ceil(self.window_seconds - (now - oldest))))
                return False, 0, retry_after
            timestamps.append(now)
            remaining = max(0, limit - len(timestamps))
            return True, remaining, 0

    def _prune(self, cutoff: float) -> None:
        stale = [
            k for k, dq in self._buckets.items()
            if not dq or dq[-1] <= cutoff
        ]
        for k in stale:
            self._buckets.pop(k, None)
        if len(self._buckets) >= self._max_keys:
            # Evict oldest-activity entries to keep memory strictly bounded.
            ordered = sorted(
                self._buckets.items(),
                key=lambda item: item[1][-1] if item[1] else 0.0,
            )
            for k, _ in ordered[: max(1, len(self._buckets) // 4)]:
                self._buckets.pop(k, None)


def classify_rate_limit_bucket(method: str, path: str) -> str | None:
    """Return bucket name ('ai', 'write', 'read') or None if exempt."""
    upper = method.upper()
    if upper == "OPTIONS" or path in _EXEMPT_RATE_LIMIT_PATHS:
        return None
    if upper == "POST" and _AI_PATH_RE.match(path):
        return "ai"
    if upper in {"POST", "PUT", "PATCH", "DELETE"}:
        return "write"
    return "read"


def extract_client_identity(scope: Scope) -> str:
    """Identify caller by hashed Bearer token (never storing raw token) or client IP."""
    auth = _get_header(scope, b"authorization")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
            return f"tok:{digest}"
    forwarded = _get_header(scope, b"x-forwarded-for")
    if forwarded:
        first_ip = forwarded.split(",", 1)[0].strip()
        if first_ip:
            return f"ip:{first_ip}"
    client = scope.get("client")
    host = client[0] if client and len(client) > 0 else "unknown"
    return f"ip:{host}"


class RateLimitMiddleware:
    """Applies per-bucket sliding-window rate limits and emits X-RateLimit-* headers."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        enabled: bool | None = None,
        window_seconds: int | None = None,
        limits: dict[str, int] | None = None,
        limiter: SlidingWindowRateLimiter | None = None,
    ) -> None:
        self.app = app
        if enabled is None:
            env_enabled = _env_bool("RATE_LIMIT_ENABLED", True)
            in_pytest = "PYTEST_CURRENT_TEST" in os.environ
            force_in_tests = _env_bool("RATE_LIMIT_FORCE_IN_TESTS", False)
            self.enabled = env_enabled and (not in_pytest or force_in_tests)
        else:
            self.enabled = bool(enabled)

        win = (
            _env_int("RATE_LIMIT_WINDOW_SECONDS", DEFAULT_WINDOW_SECONDS)
            if window_seconds is None
            else max(1, int(window_seconds))
        )
        self.limiter = limiter or SlidingWindowRateLimiter(window_seconds=win)
        self.limits = limits or {
            "ai": _env_int("RATE_LIMIT_AI_PER_MIN", DEFAULT_LIMIT_AI),
            "write": _env_int("RATE_LIMIT_WRITE_PER_MIN", DEFAULT_LIMIT_WRITE),
            "read": _env_int("RATE_LIMIT_READ_PER_MIN", DEFAULT_LIMIT_READ),
        }

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.enabled or scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = (scope.get("method") or "GET").upper()
        path = scope.get("path") or ""
        bucket = classify_rate_limit_bucket(method, path)
        if bucket is None:
            await self.app(scope, receive, send)
            return

        limit = self.limits[bucket]
        identity = extract_client_identity(scope)
        allowed, remaining, retry_after = await self.limiter.check(f"{bucket}:{identity}", limit)

        if not allowed:
            await _send_problem(
                send,
                status=429,
                title="rate_limit_exceeded",
                detail="Demasiadas solicitudes en poco tiempo. Espera unos segundos e intenta nuevamente.",
                extra_headers=[
                    (b"retry-after", str(retry_after).encode("ascii")),
                    (b"x-ratelimit-limit", str(limit).encode("ascii")),
                    (b"x-ratelimit-remaining", b"0"),
                ],
            )
            return

        async def send_with_ratelimit_headers(message: Message) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or ())
                headers.append((b"x-ratelimit-limit", str(limit).encode("ascii")))
                headers.append((b"x-ratelimit-remaining", str(remaining).encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_ratelimit_headers)
