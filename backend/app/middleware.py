"""Optional JWT gate for the whole JSON API.

`REQUIRE_AUTH=false` (the demo default) leaves the API open while still exposing
the auth endpoints. When true, every `/api/v1/*` request except login/health must
carry a valid bearer token. Role rules are intentionally simple and explicit:

* admin  - everything
* hod    - read/write domain data, no seed reset, no user administration, no deletes
* teacher- read-only, plus their own `/auth/me`
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .config import get_settings
from .db import get_session_factory
from .errors import ApiError
from .models import User
from .security import decode_token

PUBLIC_PATHS = {
    "/health",
    "/api/v1/health",
    "/api/v1/auth/login",
    "/api/docs",
    "/api/openapi.json",
}
PUBLIC_PREFIXES = ("/api/docs", "/docs")


def _error(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"ok": False, "reasons": [{"code": code, "message": message, "entities": []}]},
    )


def install_auth_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def _auth_gate(request: Request, call_next):
        settings = get_settings()
        if not settings.require_auth:
            return await call_next(request)

        path = request.url.path
        if request.method == "OPTIONS" or path in PUBLIC_PATHS:
            return await call_next(request)
        if not path.startswith("/api/v1"):
            # SPA, static assets and the top-level health check stay public.
            return await call_next(request)
        if any(path.startswith(prefix) for prefix in PUBLIC_PREFIXES):
            return await call_next(request)

        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            return _error("NOT_AUTHENTICATED", "Bearer token required.", 401)
        token = header.split(" ", 1)[1].strip()
        try:
            payload = decode_token(token)
        except ApiError as exc:
            return _error(exc.code, exc.message, exc.status_code)

        db = get_session_factory()()
        try:
            user = db.get(User, int(payload.get("sub", 0)))
            if user is None or not user.is_active:
                return _error("NOT_AUTHENTICATED", "User not found or inactive.", 401)
            request.state.user = user
            role = user.role
            method = request.method.upper()

            if role in {"teacher", "hod"} and path.startswith("/api/v1/auth/users"):
                return _error("FORBIDDEN", "Only admins may manage users.", 403)

            if role == "teacher":
                allowed = method == "GET" or path == "/api/v1/auth/me"
                if not allowed:
                    return _error(
                        "FORBIDDEN", "Teachers have read-only access in this prototype.", 403
                    )
            elif role == "hod":
                if path.startswith("/api/v1/seed"):
                    return _error("FORBIDDEN", "Only admins may reset data or manage users.", 403)
                if method == "DELETE":
                    return _error("FORBIDDEN", "Only admins may delete records.", 403)
            elif role != "admin":
                return _error("FORBIDDEN", f"Unknown role '{role}'.", 403)
        finally:
            db.close()

        return await call_next(request)
