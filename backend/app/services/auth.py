from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import timedelta

import bcrypt
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import hash_token, new_token
from app.core.errors import AppError, bad_request, conflict, forbidden, unauthorized
from app.core.timeutil import now_utc
from app.models import AuditLog, BrowserSession, Merchant, MerchantMember, User
from app.services.permissions import permissions_for

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SESSION_COOKIE = "wm_session"


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def validate_email(email: str) -> str:
    normalized = normalize_email(email)
    if len(normalized) > 255 or not EMAIL_RE.match(normalized):
        raise bad_request("请输入有效的邮箱地址")
    return normalized


def validate_password(password: str) -> None:
    if len(password or "") < 8 or len(password) > 72:
        raise bad_request("密码长度需要在 8 到 72 个字符之间")
    if len((password or "").encode("utf-8")) > 72:
        raise bad_request("密码过长：UTF-8 编码后不能超过 72 个字节")
    if password.isalpha() or password.isdigit():
        raise bad_request("密码需要同时包含字母和数字")


def generate_password(length: int = 20) -> str:
    """Generate a strong random password that satisfies the merchant policy."""
    if length < 8:
        raise ValueError("生成的密码长度不能少于 8 位")
    lower = "abcdefghjkmnpqrstuvwxyz"
    upper = "ABCDEFGHJKMNPQRSTUVWXYZ"
    digits = "23456789"
    alphabet = lower + upper + digits
    chars = [
        secrets.choice(lower),
        secrets.choice(upper),
        secrets.choice(digits),
    ]
    chars.extend(secrets.choice(alphabet) for _ in range(length - len(chars)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def hash_password(password: str) -> str:
    rounds = max(4, get_settings().password_rounds)
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=rounds)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


def register_user(db: Session, email: str, password: str, display_name: str) -> User:
    normalized = validate_email(email)
    validate_password(password)
    display_name = (display_name or "").strip()
    if not display_name or len(display_name) > 80:
        raise bad_request("请输入不超过 80 个字符的姓名或昵称")
    if db.scalar(select(User).where(User.email == normalized)):
        raise AppError(409, "EMAIL_EXISTS", "该邮箱已注册")
    user = User(
        email=normalized,
        password_hash=hash_password(password),
        display_name=display_name,
        status="active",
    )
    db.add(user)
    db.flush()
    return user


def authenticate_user(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or not verify_password(password, user.password_hash):
        raise unauthorized("邮箱或密码不正确", "INVALID_CREDENTIALS")
    if user.status != "active":
        raise forbidden("账号已被停用")
    return user


def user_memberships(db: Session, user_id: int) -> list[MerchantMember]:
    return list(
        db.scalars(
            select(MerchantMember)
            .where(MerchantMember.user_id == user_id)
            .order_by(MerchantMember.id)
        )
    )


def update_user_profile(
    db: Session,
    user: User,
    payload: dict,
    *,
    merchant_id: int | None = None,
    request: Request | None = None,
) -> list[str]:
    new_display_name: str | None = None
    new_email: str | None = None
    if "display_name" in payload:
        display_name = str(payload.get("display_name") or "").strip()
        if not display_name or len(display_name) > 80:
            raise bad_request("请输入不超过 80 个字符的姓名或昵称")
        if display_name != user.display_name:
            new_display_name = display_name
    if "email" in payload:
        email = normalize_email(str(payload.get("email") or ""))
        if email != user.email:
            if user.platform_role:
                raise bad_request("平台管理入口账号的登录邮箱由平台后台维护，不能在此修改")
            email = validate_email(email)
            exists = db.scalar(select(User.id).where(User.email == email, User.id != user.id))
            if exists is not None:
                raise conflict("该邮箱已被其他账号使用")
            if not verify_password(
                str(payload.get("current_password") or ""), user.password_hash
            ):
                raise bad_request("修改登录邮箱需要验证当前密码")
            new_email = email
    changed: list[str] = []
    if new_display_name is not None:
        user.display_name = new_display_name
        changed.append("姓名")
    if new_email is not None:
        user.email = new_email
        changed.append("登录邮箱")
    if changed:
        add_audit(
            db,
            action="account.profile_update",
            actor_user_id=user.id,
            merchant_id=merchant_id,
            target_type="user",
            target_id=str(user.id),
            detail="修改" + "、".join(changed),
            request=request,
        )
        db.flush()
    return changed


def change_password(
    db: Session,
    user: User,
    session: BrowserSession,
    current_password: str,
    new_password: str,
    *,
    merchant_id: int | None = None,
    request: Request | None = None,
) -> int:
    if not verify_password(current_password or "", user.password_hash):
        raise bad_request("当前密码不正确")
    validate_password(new_password or "")
    if verify_password(new_password, user.password_hash):
        raise bad_request("新密码不能与当前密码相同")
    user.password_hash = hash_password(new_password)
    revoked = 0
    now = now_utc()
    other_sessions = db.scalars(
        select(BrowserSession).where(
            BrowserSession.user_id == user.id,
            BrowserSession.id != session.id,
            BrowserSession.revoked_at.is_(None),
        )
    )
    for other in other_sessions:
        other.revoked_at = now
        revoked += 1
    add_audit(
        db,
        action="account.password_change",
        actor_user_id=user.id,
        merchant_id=merchant_id,
        target_type="user",
        target_id=str(user.id),
        detail=f"已退出其他设备会话 {revoked} 个" if revoked else "",
        request=request,
    )
    db.flush()
    return revoked


def _default_scope(db: Session, user: User) -> tuple[str, int | None]:
    membership = db.scalar(
        select(MerchantMember).where(MerchantMember.user_id == user.id).order_by(MerchantMember.id)
    )
    if membership:
        return "merchant", membership.merchant_id
    return "patron", None


def create_session(
    db: Session,
    user: User,
    request: Request,
    *,
    active_scope_type: str | None = None,
    active_merchant_id: int | None = None,
) -> tuple[str, BrowserSession]:
    token = new_token("sess_", 32)
    scope_type, merchant_id = _default_scope(db, user)
    if active_scope_type in {"platform", "merchant", "patron"}:
        scope_type = active_scope_type
        merchant_id = active_merchant_id if scope_type == "merchant" else None
    if scope_type == "merchant":
        membership = db.scalar(
            select(MerchantMember).where(
                MerchantMember.user_id == user.id,
                MerchantMember.merchant_id == merchant_id,
            )
        )
        if membership is None:
            raise forbidden()
    session = BrowserSession(
        token_hash=hash_token(token),
        user_id=user.id,
        active_scope_type=scope_type,
        active_merchant_id=merchant_id,
        csrf_token=secrets.token_urlsafe(28),
        expires_at=now_utc() + timedelta(days=7),
        ip_address=(request.client.host if request.client else "") or "",
        user_agent=(request.headers.get("user-agent") or "")[:300],
    )
    db.add(session)
    db.flush()
    user.last_login_at = now_utc()
    return token, session


@dataclass
class AuthContext:
    user: User
    session: BrowserSession
    membership: MerchantMember | None
    merchant: Merchant | None
    permissions: set[str]

    @property
    def is_platform(self) -> bool:
        # 平台运营后台已拆为独立服务与独立账号库；商户后端不再接受平台身份。
        return False

    @property
    def merchant_id(self) -> int | None:
        if self.session.active_scope_type == "merchant":
            return self.session.active_merchant_id
        return None


def resolve_session(db: Session, token: str | None) -> AuthContext:
    if not token:
        raise unauthorized()
    session = db.scalar(select(BrowserSession).where(BrowserSession.token_hash == hash_token(token)))
    now = now_utc()
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise unauthorized("登录已失效，请重新登录", "SESSION_EXPIRED")
    user = db.get(User, session.user_id)
    if user is None or user.status != "active":
        raise unauthorized("账号不可用", "ACCOUNT_DISABLED")
    membership = None
    merchant = None
    if session.active_scope_type == "merchant":
        membership = db.scalar(
            select(MerchantMember).where(
                MerchantMember.user_id == user.id,
                MerchantMember.merchant_id == session.active_merchant_id,
            )
        )
        merchant = db.get(Merchant, session.active_merchant_id) if session.active_merchant_id else None
        if membership is None or merchant is None:
            session.active_scope_type = "patron"
            session.active_merchant_id = None
            membership = None
            merchant = None
    if session.active_scope_type not in {"merchant", "patron"}:
        session.active_scope_type = "patron"
        session.active_merchant_id = None
    if (now - session.last_seen_at).total_seconds() > 300:
        session.last_seen_at = now
    permissions = permissions_for(
        None,
        membership.role if membership else None,
    )
    if session.active_scope_type == "patron":
        permissions = set()
    return AuthContext(user, session, membership, merchant, permissions)


def require_permission(ctx: AuthContext, permission: str) -> None:
    if permission not in ctx.permissions:
        raise forbidden()


def verify_csrf(request: Request, ctx: AuthContext) -> None:
    token = request.headers.get("x-csrf-token") or ""
    if not token or not secrets.compare_digest(token, ctx.session.csrf_token):
        raise AppError(403, "CSRF_INVALID", "页面安全令牌已失效，请刷新后重试")


def add_audit(
    db: Session,
    *,
    action: str,
    actor_user_id: int | None,
    actor_type: str = "merchant_user",
    merchant_id: int | None = None,
    app_id: int | None = None,
    target_type: str = "",
    target_id: str = "",
    detail: str = "",
    request: Request | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            actor_type=actor_type,
            merchant_id=merchant_id,
            app_id=app_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            detail=detail[:4000],
            ip_address=(request.client.host if request and request.client else "") or "",
        )
    )
