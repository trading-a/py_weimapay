from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import bcrypt
import jwt

from admin_framework.core.config import get_settings
from admin_framework.core.constants import TokenType


class TokenError(Exception):
    def __init__(self, message: str, expired: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.expired = expired


def hash_password(password: str) -> str:
    encoded = password.encode("utf-8")
    if len(encoded) > 72:
        raise ValueError("密码长度不能超过 72 字节")
    rounds = get_settings().security.bcrypt_rounds
    return bcrypt.hashpw(encoded, bcrypt.gensalt(rounds=rounds)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def _encode(
    user_id: int,
    sid: str,
    token_type: str,
    jti: str,
    expires_delta: timedelta,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "typ": token_type,
        "sid": sid,
        "jti": jti,
        "iss": settings.jwt.issuer,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    return jwt.encode(payload, settings.jwt.secret, algorithm=settings.jwt.algorithm)


def create_access_token(user_id: int, sid: str, jti: str | None = None) -> tuple[str, str]:
    settings = get_settings()
    token_jti = jti or uuid4().hex
    token = _encode(
        user_id,
        sid,
        TokenType.ACCESS,
        token_jti,
        timedelta(minutes=settings.jwt.access_expire_minutes),
    )
    return token, token_jti


def create_refresh_token(
    user_id: int,
    sid: str,
    jti: str | None = None,
    expires_at: datetime | None = None,
) -> tuple[str, str]:
    settings = get_settings()
    token_jti = jti or uuid4().hex
    if expires_at is None:
        delta = timedelta(days=settings.jwt.refresh_expire_days)
    else:
        now = datetime.now(timezone.utc)
        if expires_at.tzinfo is None:
            delta = expires_at - datetime.now()
        else:
            delta = expires_at.astimezone(timezone.utc) - now
        if delta.total_seconds() <= 0:
            raise TokenError("登录已过期", expired=True)
    token = _encode(user_id, sid, TokenType.REFRESH, token_jti, delta)
    return token, token_jti


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt.secret,
            algorithms=[settings.jwt.algorithm],
            issuer=settings.jwt.issuer,
            options={"require": ["exp", "iat", "sub", "jti", "sid", "typ"]},
            leeway=10,
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("登录已过期", expired=True) from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("登录凭证无效") from exc

    if expected_type and payload.get("typ") != expected_type:
        raise TokenError("登录凭证类型错误")
    return payload


def access_expires_in() -> int:
    return get_settings().jwt.access_expire_minutes * 60
