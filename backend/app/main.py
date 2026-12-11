"""FastAPI entrypoint. Serves the API under /api/v1 and the built React SPA."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import get_settings, validate_database_url
from .errors import ApiError, install_exception_handlers
from .middleware import install_auth_middleware
from .routers import health

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("timetable")

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    # Fail fast and loudly: the app is useless (and secrets unsafe) without Supabase.
    validate_database_url(settings.database_url)
    if settings.is_production and settings.jwt_secret.startswith("dev-only"):
        raise RuntimeError("JWT_SECRET must be set to a strong random value in production.")
    log.info("Starting %s (env=%s)", settings.app_name, settings.environment)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "CSP timetable generator. Hard constraints are never traded for soft score; "
            "generation returns HTTP 422 with structured reasons when infeasible."
        ),
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    install_exception_handlers(app)
    install_auth_middleware(app)

    app.include_router(health.router)
    app.include_router(health.router, prefix="/api/v1")

    # ---- API routers (added per phase) ----
    from .routers import (  # noqa: E402  (import after app config on purpose)
        absence,
        auth,
        benchmark,
        entities,
        exports,
        imports,
        seed,
        settings as settings_router,
        timetables,
        validate,
    )

    for r in (
        entities.router,
        imports.router,
        validate.router,
        timetables.router,
        exports.router,
        benchmark.router,
        seed.router,
        absence.router,
        settings_router.router,
        auth.router,
    ):
        app.include_router(r, prefix="/api/v1")

    # Unknown /api paths must return JSON, not the SPA shell. Without this
    # catch-all Starlette's method fallback can fall through to the root mount.
    @app.api_route(
        "/api/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def api_not_found(path: str):
        raise ApiError("NOT_FOUND", f"Unknown API route /api/{path}", status_code=404)

    # ---- static SPA ----
    if FRONTEND_DIST.is_dir() and (FRONTEND_DIST / "index.html").exists():
        class SPAStaticFiles(StaticFiles):
            async def get_response(self, path: str, scope):
                try:
                    return await super().get_response(path, scope)
                except StarletteHTTPException as exc:
                    if exc.status_code == 404 and not path.startswith("api/"):
                        return await super().get_response("index.html", scope)
                    raise

        app.mount("/", SPAStaticFiles(directory=str(FRONTEND_DIST), html=True), name="spa")
    else:
        @app.get("/", include_in_schema=False)
        def root() -> JSONResponse:
            return JSONResponse(
                {
                    "name": settings.app_name,
                    "status": "api-only (frontend/dist not built)",
                    "docs": "/api/docs",
                    "health": "/health",
                }
            )

    return app


app = create_app()
