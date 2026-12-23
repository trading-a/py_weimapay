from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from admin_framework.api.v1.router import api_router
from admin_framework.core.config import get_settings
from admin_framework.core.exceptions import BusinessError
from admin_framework.core.logger import setup_logging
from admin_framework.db.session import engine

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    setup_logging()
    settings = get_settings()

    app = FastAPI(
        title=settings.app.name,
        version="1.0.0",
        description="py-admin-framework 后台管理开发框架 API",
        docs_url="/docs" if settings.app.debug else None,
        redoc_url="/redoc" if settings.app.debug else None,
        openapi_url="/openapi.json" if settings.app.debug else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.app.cors_origins
        or ["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(api_router)

    @app.get("/health", tags=["系统"], summary="健康检查")
    def health():
        return {
            "status": "ok",
            "name": settings.app.name,
            "database": engine.url.get_backend_name(),
        }

    @app.get("/ready", tags=["系统"], summary="数据库就绪检查")
    def ready():
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.error("数据库就绪检查失败", exc_info=settings.app.debug)
            return JSONResponse(
                status_code=503,
                content={"status": "unavailable", "message": "数据库不可用"},
            )
        return {"status": "ok", "database": engine.url.get_backend_name()}

    @app.exception_handler(BusinessError)
    async def business_error_handler(_request: Request, exc: BusinessError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message, "data": None},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        location = ".".join(str(part) for part in first.get("loc", []) if part != "body")
        message = first.get("msg", "参数校验失败")
        detail = f"{location}: {message}" if location else message
        return JSONResponse(
            status_code=422,
            content={"code": 40001, "message": f"参数校验失败（{detail}）", "data": None},
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error_handler(_request: Request, exc: IntegrityError):
        logger.warning("数据库约束冲突: %s", type(exc.orig).__name__)
        return JSONResponse(
            status_code=409,
            content={"code": 40901, "message": "数据已存在或违反唯一约束", "data": None},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(_request: Request, exc: StarletteHTTPException):
        code = {401: 40101, 403: 40301, 404: 40401}.get(exc.status_code, exc.status_code * 100)
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        if exc.status_code == 401 and not message:
            message = "未认证或登录已失效"
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": code, "message": message, "data": None},
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(_request: Request, exc: Exception):
        if settings.app.debug:
            logger.exception("未处理异常: %s", exc)
        else:
            logger.error("未处理异常: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"code": 50000, "message": "服务器内部错误", "data": None},
        )

    return app


app = create_app()
