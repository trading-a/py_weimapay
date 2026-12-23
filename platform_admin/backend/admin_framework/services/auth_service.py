from __future__ import annotations

from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from starlette.requests import Request

from admin_framework.core.config import get_settings
from admin_framework.core.constants import RevokeReason, TokenType
from admin_framework.core.deps import AuthContext
from admin_framework.core.exceptions import AuthError, BusinessError, NotFoundError
from admin_framework.core.security import (
    TokenError,
    access_expires_in,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from admin_framework.models.log import LoginLog
from admin_framework.models.session import UserSession
from admin_framework.models.user import User
from admin_framework.schemas.auth import LoginIn, ProfileUpdateIn
from admin_framework.utils.request import get_client_ip, get_user_agent
from admin_framework.utils.validation import normalize_email


def validate_password(password: str) -> None:
    settings = get_settings()
    min_length = settings.security.password_min_length
    if len(password) < min_length:
        raise BusinessError(f"密码长度不能少于 {min_length} 位")
    if len(password.encode("utf-8")) > 72:
        raise BusinessError("密码长度不能超过 72 字节")


def log_login(
    db: Session,
    *,
    username: str,
    status: int,
    message: str,
    user_id: int | None = None,
    request: Request | None = None,
) -> None:
    db.add(
        LoginLog(
            user_id=user_id,
            username=username,
            ip=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=status,
            message=message,
        )
    )
    db.commit()


def revoke_user_sessions(
    db: Session,
    user_id: int,
    reason: str,
    keep_sid: str | None = None,
) -> int:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(), revoked_reason=reason)
    )
    if keep_sid:
        stmt = stmt.where(UserSession.sid != keep_sid)
    result = db.execute(stmt)
    return int(result.rowcount or 0)


def login(db: Session, payload: LoginIn, request: Request | None) -> dict:
    username = payload.username.strip().lower()
    user = db.scalar(
        select(User).where(
            func.lower(User.username) == username, User.deleted_at.is_(None)
        )
    )
    if user is None or not verify_password(payload.password, user.password):
        log_login(
            db,
            username=username,
            status=0,
            message="用户名或密码错误",
            user_id=user.id if user else None,
            request=request,
        )
        raise BusinessError("用户名或密码错误", status_code=400)

    if user.status != 1:
        log_login(
            db,
            username=username,
            status=0,
            message="账号已禁用",
            user_id=user.id,
            request=request,
        )
        raise BusinessError("账号已禁用", status_code=400)

    now = datetime.now()
    sid = str(uuid4())
    refresh_jti = uuid4().hex
    expires_at = now + timedelta(days=get_settings().jwt.refresh_expire_days)
    session = UserSession(
        sid=sid,
        user_id=user.id,
        refresh_jti=refresh_jti,
        ip=get_client_ip(request),
        user_agent=get_user_agent(request),
        login_at=now,
        last_active_at=now,
        expires_at=expires_at,
    )
    user.last_login_at = now
    user.last_login_ip = get_client_ip(request)
    db.add(session)
    db.add(
        LoginLog(
            user_id=user.id,
            username=username,
            ip=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=1,
            message="登录成功",
        )
    )
    db.commit()

    access_token, _ = create_access_token(user.id, sid)
    refresh_token, _ = create_refresh_token(user.id, sid, refresh_jti, expires_at)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": access_expires_in(),
        "user": {
            "id": user.id,
            "username": user.username,
            "nickname": user.nickname,
            "is_superadmin": user.is_superadmin,
        },
    }


def refresh(db: Session, refresh_token: str) -> dict:
    try:
        payload = decode_token(refresh_token, expected_type=TokenType.REFRESH)
    except TokenError as exc:
        raise AuthError(exc.message, code=40102 if exc.expired else 40101) from exc

    sid = payload.get("sid")
    jti = payload.get("jti")
    session = db.scalar(select(UserSession).where(UserSession.sid == sid))
    now = datetime.now()
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise AuthError("登录会话已失效", code=40103)

    if jti != session.refresh_jti:
        # Token reuse or a lost rotation race: revoke the whole session.
        session.revoked_at = now
        session.revoked_reason = RevokeReason.REFRESH_REUSE
        db.commit()
        raise AuthError("刷新令牌已失效", code=40103)

    user = db.get(User, session.user_id)
    if user is None or user.deleted_at is not None or user.status != 1:
        session.revoked_at = now
        session.revoked_reason = "user_disabled"
        db.commit()
        raise AuthError("账号不可用", code=40103)

    new_jti = uuid4().hex
    result = db.execute(
        update(UserSession)
        .where(
            UserSession.id == session.id,
            UserSession.refresh_jti == jti,
            UserSession.revoked_at.is_(None),
        )
        .values(refresh_jti=new_jti, last_active_at=now)
    )
    db.commit()
    if not result.rowcount:
        raise AuthError("刷新令牌已失效，请重试", code=40103)

    access_token, _ = create_access_token(user.id, sid)
    new_refresh, _ = create_refresh_token(
        user.id, sid, new_jti, expires_at=session.expires_at
    )
    return {
        "access_token": access_token,
        "refresh_token": new_refresh,
        "token_type": "Bearer",
        "expires_in": access_expires_in(),
        "user": None,
    }


def logout(db: Session, auth: AuthContext) -> None:
    if auth.session.revoked_at is None:
        auth.session.revoked_at = datetime.now()
        auth.session.revoked_reason = RevokeReason.LOGOUT
        db.commit()


def change_password(db: Session, auth: AuthContext, old_password: str, new_password: str) -> None:
    if not verify_password(old_password, auth.user.password):
        raise BusinessError("原密码不正确")
    validate_password(new_password)
    if old_password == new_password:
        raise BusinessError("新密码不能与原密码相同")
    auth.user.password = hash_password(new_password)
    revoke_user_sessions(db, auth.user.id, RevokeReason.PASSWORD_CHANGE)
    db.commit()


def update_profile(db: Session, auth: AuthContext, payload: ProfileUpdateIn) -> dict:
    data = payload.model_dump(exclude_unset=True)
    if "email" in data:
        email = normalize_email(data["email"])
        if email:
            exists = db.scalar(
                select(User.id).where(User.email == email, User.id != auth.user.id)
            )
            if exists:
                raise BusinessError("邮箱已被使用")
        auth.user.email = email
    if "nickname" in data:
        nickname = (data["nickname"] or "").strip()
        if not nickname:
            raise BusinessError("昵称不能为空")
        auth.user.nickname = nickname
    for field in ("phone", "gender", "avatar"):
        if field in data:
            value = data[field]
            if field == "avatar" and isinstance(value, str):
                value = value.strip() or None
            setattr(auth.user, field, value)
    db.commit()
    return me_payload(db, auth)


def me_payload(db: Session, auth: AuthContext) -> dict:
    permissions = (
        ["*:*:*"] if auth.user.is_superadmin else sorted(auth.permissions)
    )
    user = auth.user
    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "email": user.email,
        "phone": user.phone,
        "gender": user.gender,
        "avatar": user.avatar,
        "is_superadmin": user.is_superadmin,
        "roles": [
            {"id": role.id, "name": role.name, "code": role.code} for role in auth.roles
        ],
        "permissions": permissions,
    }


def get_my_routes(db: Session, auth: AuthContext) -> list[dict]:
    from admin_framework.services.menu_service import build_user_routes

    return build_user_routes(db, auth.user)


def get_user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise NotFoundError("用户不存在")
    return user
