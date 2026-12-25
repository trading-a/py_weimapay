from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.db import engine
from app.core.errors import AppError
from app.gateway.app_push import router as app_push_router
from app.gateway.checkout import assets_router as checkout_assets_router
from app.gateway.checkout import router as checkout_router
from app.gateway.interface import router as interface_router
from app.gateway.internal import router as internal_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("weimapay.gateway")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Weimapay Gateway",
        version="1.0.0",
        docs_url="/docs" if settings.enable_api_docs and not settings.production else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_api_docs and not settings.production else None,
    )
    app.include_router(interface_router)
    app.include_router(app_push_router)
    app.include_router(checkout_router)
    app.include_router(checkout_assets_router)
    app.include_router(internal_router)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        if settings.production and request.url.path.startswith("/internal/"):
            client_host = request.client.host if request.client else ""
            if client_host not in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}:
                # The public gateway port must never expose management-only endpoints,
                # even though they also require the service token.
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
        request_id = request.headers.get("x-request-id") or "req_" + uuid.uuid4().hex[:20]
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/c/"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                "frame-ancestors 'none'; base-uri 'none'"
            )
        return response

    @app.exception_handler(AppError)
    async def app_error(_request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "request_id": "req_" + uuid.uuid4().hex[:20],
                "code": exc.code,
                "message": exc.message,
                "data": None,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(part) for part in first.get("loc", []) if part != "body")
        message = first.get("msg", "参数校验失败")
        return JSONResponse(
            status_code=422,
            content={
                "request_id": "req_" + uuid.uuid4().hex[:20],
                "code": "INVALID_REQUEST",
                "message": f"{field}: {message}" if field else message,
                "data": None,
            },
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error(_request: Request, _exc: IntegrityError):
        return JSONResponse(
            status_code=409,
            content={
                "request_id": "req_" + uuid.uuid4().hex[:20],
                "code": "CONFLICT",
                "message": "数据已存在或状态冲突",
                "data": None,
            },
        )

    @app.get("/healthz", tags=["health"])
    def healthz():
        return {"status": "ok", "service": "gateway"}

    @app.get("/readyz", tags=["health"])
    def readyz():
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            logger.exception("gateway readiness check failed")
            return JSONResponse(
                status_code=503, content={"status": "unavailable", "service": "gateway"}
            )
        return {"status": "ok", "service": "gateway"}

    @app.exception_handler(Exception)
    async def unhandled_error(_request: Request, exc: Exception):
        logger.exception("unhandled gateway error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "request_id": "req_" + uuid.uuid4().hex[:20],
                "code": "INTERNAL_ERROR",
                "message": "服务暂时不可用，请稍后查询订单状态",
                "data": None,
            },
        )

    return app


app = create_app()
