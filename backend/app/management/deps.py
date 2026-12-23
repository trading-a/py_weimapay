from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import forbidden
from app.services.auth import (
    SESSION_COOKIE,
    AuthContext,
    resolve_session,
    verify_csrf,
)


def get_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    return resolve_session(db, request.cookies.get(SESSION_COOKIE))


def csrf_auth(request: Request, ctx: AuthContext = Depends(get_auth)) -> AuthContext:
    verify_csrf(request, ctx)
    return ctx


def require_scope_permission(
    ctx: AuthContext, *, platform: str | None = None, merchant: str | None = None
) -> None:
    if ctx.is_platform:
        if not platform or platform not in ctx.permissions:
            raise forbidden()
        return
    if ctx.merchant_id is not None:
        if not merchant or merchant not in ctx.permissions:
            raise forbidden()
        return
    raise forbidden()


def require_platform(ctx: AuthContext, permission: str) -> None:
    if not ctx.is_platform or permission not in ctx.permissions:
        raise forbidden()


def require_active_merchant(ctx: AuthContext, permission: str) -> int:
    if ctx.is_platform or ctx.merchant_id is None or not ctx.merchant:
        raise forbidden("请先进入一个商户控制台")
    if permission not in ctx.permissions:
        raise forbidden()
    return ctx.merchant_id

