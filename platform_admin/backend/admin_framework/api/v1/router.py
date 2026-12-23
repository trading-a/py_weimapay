from __future__ import annotations

from fastapi import APIRouter

from admin_framework.api.v1 import (
    auth,
    logs,
    menus,
    roles,
    users,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(roles.router)
api_router.include_router(menus.router)
api_router.include_router(logs.router)
