"""Tests for HRD-1 HTTP hardening, CORS scoping, body size limits, and rate limiting."""

from __future__ import annotations

from pathlib import Path
import re
import sys

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import http_hardening


def _build_test_app(
    *,
    enable_hsts: bool = True,
    max_bytes: int = 256,
    rate_limit_enabled: bool = True,
    limits: dict[str, int] | None = None,
    clock=None,
    cors_origins: list[str] | None = None,
    cors_regex: str | None = http_hardening.PROD_VERCEL_PREVIEW_REGEX,
) -> FastAPI:
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "healthy"}

    @app.get("/v1/scenarios")
    def scenarios():
        return {"items": []}

    @app.post("/v1/sessions")
    async def create_session(request: Request):
        body = await request.body()
        return {"size": len(body)}

    @app.post("/v1/sessions/{session_id}/body-calibration/evaluations")
    async def evaluate_body(session_id: str, request: Request):
        body = await request.body()
        return {"sessionId": session_id, "size": len(body)}

    @app.post("/v1/interview-live/sessions/{session_id}/turns")
    async def submit_turn(session_id: str, request: Request):
        body = await request.body()
        return {"sessionId": session_id, "size": len(body)}

    @app.post("/v1/master/microlessons/{lesson_id}/video")
    async def upload_video(lesson_id: str, request: Request):
        body = await request.body()
        return {"lessonId": lesson_id, "size": len(body)}

    limiter = http_hardening.SlidingWindowRateLimiter(
        window_seconds=60,
        clock=clock or (lambda: 1000.0),
    )
    app.add_middleware(http_hardening.BodySizeLimitMiddleware, max_bytes=max_bytes)
    app.add_middleware(
        http_hardening.RateLimitMiddleware,
        enabled=rate_limit_enabled,
        limits=limits or {"ai": 2, "write": 3, "read": 4},
        limiter=limiter,
    )
    app.add_middleware(http_hardening.SecurityHeadersMiddleware, enable_hsts=enable_hsts)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins or ["https://vox-ready.vercel.app"],
        allow_origin_regex=cors_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["*"],
    )
    return app


def test_security_headers_applied_with_and_without_hsts():
    prod_client = TestClient(_build_test_app(enable_hsts=True, rate_limit_enabled=False))
    res = prod_client.get("/v1/scenarios")
    assert res.status_code == 200
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "no-referrer"
    assert res.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert "max-age=31536000" in res.headers["strict-transport-security"]

    dev_client = TestClient(_build_test_app(enable_hsts=False, rate_limit_enabled=False))
    dev_res = dev_client.get("/v1/scenarios")
    assert dev_res.status_code == 200
    assert dev_res.headers["x-content-type-options"] == "nosniff"
    assert "strict-transport-security" not in dev_res.headers


def test_cors_config_scopes_production_to_explicit_origins_and_voxready_previews(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("CORS_ORIGINS", "https://vox-ready.vercel.app")
    monkeypatch.delenv("CORS_ORIGIN_REGEX", raising=False)

    origins, regex = http_hardening.resolve_cors_config()
    assert origins == ["https://vox-ready.vercel.app"]
    assert regex is not None
    pattern = re.compile(regex)

    # Allowed: VoxReady production and VoxReady preview deployments
    assert pattern.match("https://vox-ready.vercel.app")
    assert pattern.match("https://vox-ready-git-fix-abc123.vercel.app")

    # Blocked: unrelated Vercel/Azure Static Web Apps/localhost origins
    assert not pattern.match("https://evil-other-app.vercel.app")
    assert not pattern.match("https://evil.azurestaticapps.net")
    assert not pattern.match("http://localhost:3000")

    client = TestClient(_build_test_app(rate_limit_enabled=False, cors_origins=origins, cors_regex=regex))
    ok = client.get("/v1/scenarios", headers={"Origin": "https://vox-ready-git-preview-1.vercel.app"})
    assert ok.headers.get("access-control-allow-origin") == "https://vox-ready-git-preview-1.vercel.app"

    blocked = client.get("/v1/scenarios", headers={"Origin": "https://attacker.vercel.app"})
    assert "access-control-allow-origin" not in blocked.headers


def test_api_docs_open_by_default_and_can_be_disabled(monkeypatch):
    monkeypatch.delenv("ENABLE_API_DOCS", raising=False)
    assert http_hardening.resolve_api_docs_urls() == {
        "docs_url": "/docs",
        "redoc_url": "/redoc",
        "openapi_url": "/openapi.json",
    }

    monkeypatch.setenv("ENABLE_API_DOCS", "false")
    assert http_hardening.resolve_api_docs_urls() == {
        "docs_url": None,
        "redoc_url": None,
        "openapi_url": None,
    }


def test_body_size_limit_blocks_large_json_but_allows_multimedia_uploads():
    client = TestClient(_build_test_app(max_bytes=128, rate_limit_enabled=False))

    small = client.post("/v1/sessions", content=b'{"a":1}', headers={"Content-Type": "application/json"})
    assert small.status_code == 200

    large = client.post(
        "/v1/sessions",
        content=b"x" * 200,
        headers={"Content-Type": "application/json", "Origin": "https://vox-ready.vercel.app"},
    )
    assert large.status_code == 413
    assert large.headers["content-type"].startswith("application/problem+json")
    assert large.headers["cache-control"] == "no-store"
    assert large.headers["x-content-type-options"] == "nosniff"
    assert large.headers["access-control-allow-origin"] == "https://vox-ready.vercel.app"
    assert large.json()["title"] == "payload_too_large"

    calibration = client.post("/v1/sessions/s-1/body-calibration/evaluations", content=b"c" * 500)
    assert calibration.status_code == 200 and calibration.json()["size"] == 500
    too_large_calibration = client.post("/v1/sessions/s-1/body-calibration/evaluations",
                                        content=b"c" * (http_hardening.MAX_BODY_CALIBRATION_BYTES + 1))
    assert too_large_calibration.status_code == 413

    # Multimedia endpoints bypass the JSON body cap and enforce their own limits.
    turn_res = client.post("/v1/interview-live/sessions/s-1/turns", content=b"a" * 500)
    assert turn_res.status_code == 200 and turn_res.json()["size"] == 500

    video_res = client.post("/v1/master/microlessons/m-1/video", content=b"v" * 500)
    assert video_res.status_code == 200 and video_res.json()["size"] == 500


def test_rate_limit_enforces_buckets_isolates_callers_recovers_and_exempts_health():
    now = [1000.0]
    app = _build_test_app(limits={"ai": 2, "write": 2, "read": 3}, clock=lambda: now[0])
    client = TestClient(app)

    # 1. AI bucket: 2 allowed, 3rd returns 429 with Retry-After, CORS & security headers
    h_user_a = {"Authorization": "Bearer token-user-a", "Origin": "https://vox-ready.vercel.app"}
    h_user_b = {"Authorization": "Bearer token-user-b", "Origin": "https://vox-ready.vercel.app"}

    r1 = client.post("/v1/interview-live/sessions/s1/turns", content=b"1", headers=h_user_a)
    r2 = client.post("/v1/interview-live/sessions/s1/turns", content=b"2", headers=h_user_a)
    r3 = client.post("/v1/interview-live/sessions/s1/turns", content=b"3", headers=h_user_a)
    assert r1.status_code == 200 and r1.headers["x-ratelimit-remaining"] == "1"
    assert r2.status_code == 200 and r2.headers["x-ratelimit-remaining"] == "0"
    assert r3.status_code == 429
    assert r3.headers["content-type"].startswith("application/problem+json")
    assert r3.headers["cache-control"] == "no-store"
    assert int(r3.headers["retry-after"]) >= 1
    assert r3.headers["x-ratelimit-limit"] == "2"
    assert r3.headers["x-ratelimit-remaining"] == "0"
    assert r3.headers["x-content-type-options"] == "nosniff"
    assert r3.headers["access-control-allow-origin"] == "https://vox-ready.vercel.app"
    assert r3.json()["title"] == "rate_limit_exceeded"

    # 2. Caller isolation: User B is unaffected by User A hitting 429
    rb = client.post("/v1/interview-live/sessions/s1/turns", content=b"1", headers=h_user_b)
    assert rb.status_code == 200

    # 3. Bucket isolation: User A can still read /v1/scenarios
    r_read = client.get("/v1/scenarios", headers=h_user_a)
    assert r_read.status_code == 200
    assert r_read.headers["x-ratelimit-limit"] == "3"

    # 4. Exemptions: /health and OPTIONS are never rate-limited
    for _ in range(10):
        assert client.get("/health").status_code == 200
        assert client.options(
            "/v1/scenarios",
            headers={"Origin": "https://vox-ready.vercel.app", "Access-Control-Request-Method": "GET"},
        ).status_code == 200

    # 5. Window recovery after 61 seconds
    now[0] += 61.0
    r_after = client.post("/v1/interview-live/sessions/s1/turns", content=b"4", headers=h_user_a)
    assert r_after.status_code == 200
