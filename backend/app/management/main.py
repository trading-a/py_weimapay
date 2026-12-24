from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.db import engine
from app.core.errors import AppError
from app.core.frontend_host import mount_spa_frontend
from app.management.console import router as console_router
from app.management.docs import router as docs_router
from app.management.downloads import router as downloads_router
from app.management.public import router as public_router
from app.management.qrcodes import router as qrcodes_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("weimapay.management")


def create_app(frontend_dist: str | Path | None = None) -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Weimapay Management",
        version="1.0.0",
        docs_url="/api/docs" if settings.enable_api_docs and not settings.production else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.enable_api_docs and not settings.production else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            settings.management_public_url.rstrip("/"),
        ],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )
    app.include_router(public_router)
    app.include_router(docs_router)
    app.include_router(downloads_router)
    app.include_router(console_router)
    app.include_router(qrcodes_router)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or "req_" + uuid.uuid4().hex[:20]
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(AppError)
    async def app_error(_request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": exc.code,
                "message": exc.message,
                "request_id": "req_" + uuid.uuid4().hex[:20],
            },
        )

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        return JSONResponse(status_code=exc.status_code, content={"code": "HTTP_ERROR", "message": message})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        message = first.get("msg", "参数校验失败")
        field = ".".join(str(part) for part in first.get("loc", []) if part != "body")
        return JSONResponse(
            status_code=422,
            content={
                "code": "INVALID_REQUEST",
                "message": f"{field}: {message}" if field else message,
            },
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error(_request: Request, _exc: IntegrityError):
        return JSONResponse(
            status_code=409,
            content={"code": "CONFLICT", "message": "数据已存在或违反约束"},
        )

    @app.get("/healthz", tags=["health"])
    def healthz():
        return {"status": "ok", "service": "management"}

    @app.get("/readyz", tags=["health"])
    def readyz():
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            logger.exception("management readiness check failed")
            return JSONResponse(
                status_code=503, content={"status": "unavailable", "service": "management"}
            )
        return {"status": "ok", "service": "management"}

    dist = Path(frontend_dist).resolve() if frontend_dist else settings.frontend_dist_path
    frontend_mounted = dist is not None and mount_spa_frontend(
        app,
        dist,
        reserved_first_segments={"api", "healthz", "readyz"},
    )
    if not frontend_mounted:

        @app.get("/", include_in_schema=False)
        def frontend_missing():
            return HTMLResponse(
                "<h1>Weimapay 管理服务正在运行</h1>"
                "<p>管理前端尚未构建。开发环境请启动 Vite，生产环境请先执行前端构建。</p>"
                '<p><a href="/api/docs">开发接口文档</a></p>'
            )

    @app.exception_handler(Exception)
    async def unhandled_error(_request: Request, exc: Exception):
        logger.exception("unhandled management error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"code": "INTERNAL_ERROR", "message": "服务暂时不可用，请稍后重试"},
        )

    return app


app = create_app()
