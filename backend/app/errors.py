"""Uniform structured error responses: {ok: false, reasons: [{code, message, entities}]}."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        entities: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.entities = entities or []

    def payload(self) -> dict[str, Any]:
        return {
            "ok": False,
            "reasons": [
                {"code": self.code, "message": self.message, "entities": self.entities}
            ],
        }


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.payload())

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        reasons = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", []) if p != "body")
            reasons.append(
                {
                    "code": "validation_error",
                    "message": f"{loc}: {err.get('msg', 'invalid value')}",
                    "entities": [],
                }
            )
        return JSONResponse(status_code=422, content={"ok": False, "reasons": reasons})

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict) and "reasons" in detail:
            return JSONResponse(status_code=exc.status_code, content={"ok": False, **detail})
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "ok": False,
                "reasons": [
                    {"code": f"http_{exc.status_code}", "message": str(detail), "entities": []}
                ],
            },
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:  # pragma: no cover
        return JSONResponse(
            status_code=500,
            content={
                "ok": False,
                "reasons": [
                    {
                        "code": "internal_error",
                        "message": f"{type(exc).__name__}: {exc}",
                        "entities": [],
                    }
                ],
            },
        )
