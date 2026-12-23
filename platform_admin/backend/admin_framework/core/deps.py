from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from admin_framework.core.constants import (
    ALL_PERMISSIONS,
    LAST_ACTIVE_THROTTLE_SECONDS,
    Status,
    TokenType,
)
from admin_framework.core.exceptions import AuthError, ForbiddenError
from admin_framework.core.security import TokenError, decode_token
from admin_framework.db.session import get_db
from admin_framework.models.associations import role_menu, user_role
from admin_framework.models.menu import Menu
from admin_framework.models.role import Role
from admin_framework.models.session import UserSession
from admin_framework.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    user: User
    session: UserSession
    roles: list[Role]
    permissions: set[str]

    @property
    def is_superadmin(self) -> bool:
        return bool(self.user.is_superadmin)


def _load_permissions(db: Session, user: User) -> set[str]:
    if user.is_superadmin:
        return {ALL_PERMISSIONS}
    stmt = (
        select(Menu.permission)
        .select_from(Menu)
        .join(role_menu, role_menu.c.menu_id == Menu.id)
        .join(user_role, user_role.c.role_id == role_menu.c.role_id)
        .join(Role, Role.id == user_role.c.role_id)
        .where(
            user_role.c.user_id == user.id,
            Role.status == Status.ENABLED,
            Role.deleted_at.is_(None),
            Menu.status == Status.ENABLED,
            Menu.deleted_at.is_(None),
            Menu.permission.is_not(None),
            Menu.permission != "",
        )
        .distinct()
    )
    return {code for code in db.scalars(stmt).all() if code}


def get_current_auth(
    request: Request,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthContext:
    if credentials is None or not credentials.credentials:
        raise AuthError("请先登录")

    try:
        payload = decode_token(credentials.credentials, expected_type=TokenType.ACCESS)
    except TokenError as exc:
        raise AuthError(exc.message, code=40102 if exc.expired else 40101) from exc

    sid = payload.get("sid")
    try:
        user_id = int(payload.get("sub", ""))
    except (TypeError, ValueError) as exc:
        raise AuthError("登录凭证无效") from exc

    session = db.scalar(select(UserSession).where(UserSession.sid == sid))
    now = datetime.now()
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise AuthError("登录会话已失效", code=40103)
    if session.user_id != user_id:
        raise AuthError("登录会话已失效", code=40103)

    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise AuthError("用户不存在或已被删除", code=40103)
    if user.status != Status.ENABLED:
        session.revoked_at = now
        session.revoked_reason = "user_disabled"
        db.commit()
        raise AuthError("账号已被禁用", code=40103)

    roles = [
        role
        for role in user.roles
        if role.status == Status.ENABLED and role.deleted_at is None
    ]
    auth = AuthContext(
        user=user, session=session, roles=roles, permissions=_load_permissions(db, user)
    )

    if session.last_active_at is None or session.last_active_at < now - timedelta(
        seconds=LAST_ACTIVE_THROTTLE_SECONDS
    ):
        session.last_active_at = now
        db.commit()

    request.state.auth = auth
    return auth


def require_perm(code: str):
    def checker(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
        if auth.is_superadmin or code in auth.permissions:
            return auth
        raise ForbiddenError(f"缺少权限: {code}")

    return checker


def require_any_perm(*codes: str):
    def checker(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
        if auth.is_superadmin or any(code in auth.permissions for code in codes):
            return auth
        raise ForbiddenError("没有操作权限")

    return checker
