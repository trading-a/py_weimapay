from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import bad_request, forbidden
from app.core.timeutil import now_utc
from app.management.deps import csrf_auth, get_auth
from app.models import BrowserSession, ChannelAccount, MerchantMember
from app.services.auth import (
    SESSION_COOKIE,
    AuthContext,
    authenticate_user,
    change_password as change_user_password,
    create_session,
    normalize_email,
    register_user,
    update_user_profile,
)
from app.services.control import create_merchant, serialize_me
from app.services.system_configs import get_platform_features, require_merchant_registration

router = APIRouter(prefix="/api")


def _platform_handoff_token(email: str) -> str:
    settings = get_settings()
    payload = {
        "sub": email.lower(),
        "exp": int(time.time()) + 60,
        "jti": secrets.token_urlsafe(18),
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    encoded = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    signature = hmac.new(
        settings.platform_handoff_secret.encode("utf-8"),
        encoded.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{encoded}.{signature}"


@router.get("/auth/platform-entry")
def platform_admin_entry(ctx: AuthContext = Depends(get_auth)):
    """平台管理员在商户门户登录后的跳转入口：只发放独立平台后台的短时登录凭据。"""
    if not ctx.user.platform_role or not ctx.user.email:
        raise forbidden("当前账号没有平台管理入口")
    settings = get_settings()
    token = _platform_handoff_token(ctx.user.email)
    target = f"{settings.platform_admin_url.rstrip('/')}/sso?token={quote(token)}"
    return RedirectResponse(target, status_code=302)


def _set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=7 * 24 * 3600,
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/site")
def site_info(db: Session = Depends(get_db)):
    settings = get_settings()
    channels = list(
        db.scalars(
            select(ChannelAccount)
            .where(ChannelAccount.enabled.is_(True))
            .where(ChannelAccount.provider != "test")
            .order_by(ChannelAccount.sort_order, ChannelAccount.id)
        )
    )
    return {
        "name": settings.site_name,
        "tagline": settings.site_tagline,
        "contact": settings.public_contact,
        "environment": settings.env,
        "features": get_platform_features(db),
        "channels": [
            {
                "code": c.code,
                "display_name": c.display_name,
                "channel_type": c.channel_type,
            }
            for c in channels
        ],
    }


@router.post("/auth/register")
def register(payload: dict, request: Request, db: Session = Depends(get_db)):
    email = payload.get("email") or ""
    password = payload.get("password") or ""
    display_name = payload.get("display_name") or ""
    merchant_name = str(payload.get("merchant_name") or "").strip()
    if merchant_name:
        require_merchant_registration(db)
    user = register_user(db, email, password, display_name)
    created_merchant = None
    if merchant_name:
        created_merchant, membership = create_merchant(
            db,
            name=merchant_name,
            owner_user_id=user.id,
            contact_email=normalize_email(email),
            contact_name=display_name,
        )
    token, session = create_session(
        db,
        user,
        request,
        active_scope_type="merchant" if created_merchant else None,
        active_merchant_id=created_merchant.id if created_merchant else None,
    )
    db.commit()
    from app.services.auth import resolve_session

    ctx = resolve_session(db, token)
    result = serialize_me(db, ctx)
    result["created_merchant"] = (
        {"id": created_merchant.id, "name": created_merchant.name, "status": created_merchant.status}
        if created_merchant
        else None
    )
    db.commit()
    final = JSONResponse(result)
    _set_session_cookie(final, token)
    return final


@router.post("/auth/login")
def login(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = authenticate_user(db, payload.get("email") or "", payload.get("password") or "")
    token, _session = create_session(db, user, request)
    db.commit()
    from app.services.auth import resolve_session

    ctx = resolve_session(db, token)
    db.commit()
    result = JSONResponse(serialize_me(db, ctx))
    _set_session_cookie(result, token)
    return result


@router.get("/auth/me")
def me(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    data = serialize_me(db, ctx)
    db.commit()
    return data


@router.patch("/auth/profile")
def update_profile(
    payload: dict,
    request: Request,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    update_user_profile(
        db, ctx.user, payload, merchant_id=ctx.merchant_id, request=request
    )
    data = serialize_me(db, ctx)
    db.commit()
    return data


@router.post("/auth/change-password")
def change_password(
    payload: dict,
    request: Request,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    revoked = change_user_password(
        db,
        ctx.user,
        ctx.session,
        str(payload.get("current_password") or ""),
        str(payload.get("new_password") or ""),
        merchant_id=ctx.merchant_id,
        request=request,
    )
    db.commit()
    return {"ok": True, "revoked_sessions": revoked}


@router.post("/auth/logout")
def logout(request: Request, ctx: AuthContext = Depends(csrf_auth), db: Session = Depends(get_db)):
    session = db.get(BrowserSession, ctx.session.id)
    if session:
        session.revoked_at = now_utc()
    db.commit()

    result = JSONResponse({"ok": True})
    _clear_session_cookie(result)
    return result


@router.post("/auth/switch-scope")
def switch_scope(
    payload: dict,
    request: Request,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    scope_type = payload.get("type")
    merchant_id = payload.get("merchant_id")
    session = db.get(BrowserSession, ctx.session.id)
    if session is None:
        raise bad_request("会话不存在")
    if scope_type == "merchant":
        try:
            merchant_id = int(merchant_id)
        except (TypeError, ValueError) as exc:
            raise bad_request("请选择商户") from exc
        membership = db.scalar(
            select(MerchantMember).where(
                MerchantMember.user_id == ctx.user.id,
                MerchantMember.merchant_id == merchant_id,
            )
        )
        if membership is None:
            raise forbidden()
        session.active_scope_type = "merchant"
        session.active_merchant_id = merchant_id
    elif scope_type == "patron":
        session.active_scope_type = "patron"
        session.active_merchant_id = None
    else:
        raise bad_request("工作范围不正确")
    db.commit()
    from app.services.auth import resolve_session

    fresh = resolve_session(db, request.cookies.get(SESSION_COOKIE) or "")
    data = serialize_me(db, fresh)
    db.commit()
    return data
