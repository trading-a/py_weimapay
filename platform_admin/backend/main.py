from __future__ import annotations

import sys
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

ADMIN_BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = ADMIN_BACKEND_DIR.parents[1]
BUSINESS_BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BUSINESS_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BUSINESS_BACKEND_DIR))

from admin_framework.main import create_app  # noqa: E402
from business_api.handoff import router as handoff_router  # noqa: E402
from business_api.router import router as payment_admin_router  # noqa: E402
from business_api.system_configs import router as system_configs_router  # noqa: E402
from app.core.frontend_host import mount_spa_frontend  # noqa: E402
from app.core.errors import AppError as PaymentAppError  # noqa: E402

app = create_app()
app.title = "微码支付平台运营后台"
app.description = "独立平台运营后台：商户审核、渠道、支付运营、审计。不包含商户工作台。"
app.include_router(payment_admin_router, prefix="/api/v1")
app.include_router(system_configs_router, prefix="/api/v1")
app.include_router(handoff_router, prefix="/api/v1")
mount_spa_frontend(
    app,
    ADMIN_BACKEND_DIR.parent / "frontend" / "dist",
    reserved_first_segments={"api", "docs", "redoc", "openapi.json", "health", "ready"},
)


@app.exception_handler(PaymentAppError)
async def payment_error_handler(_request: Request, exc: PaymentAppError):
    code = {400: 40001, 401: 40101, 403: 40301, 404: 40401, 409: 40901}.get(exc.status_code, exc.status_code * 100)
    return JSONResponse(status_code=exc.status_code, content={"code": code, "message": exc.message, "data": None})
