from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from admin_framework.core.exceptions import BusinessError
from admin_framework.core.config import get_settings as get_admin_settings
from admin_framework.core.response import success
from admin_framework.core.security import access_expires_in, create_access_token, create_refresh_token
from admin_framework.db.session import get_db
from admin_framework.models.log import LoginLog
from admin_framework.models.session import UserSession
from admin_framework.models.user import User
from admin_framework.utils.request import get_client_ip, get_user_agent
from app.core.config import get_settings as get_payment_settings

router = APIRouter(prefix="/auth", tags=["平台管理入口"])


@router.post("/handoff")
def handoff_login(payload: dict, request: Request, db: Session = Depends(get_db)):
    """接受商户门户为平台管理员签发的 60 秒短时凭据，换取独立后台 JWT。"""
    token = str(payload.get("token") or "")
    try:
        encoded, signature = token.split(".", 1)
        secret = get_payment_settings().platform_handoff_secret
        expected = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ValueError("signature")
        raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        data = json.loads(raw.decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            raise ValueError("expired")
        email = str(data.get("sub") or "").strip().lower()
    except Exception as exc:
        raise BusinessError("平台管理入口凭据无效或已过期，请从商户门户重新进入", status_code=403) from exc
    if not email:
        raise BusinessError("平台管理入口凭据无效", status_code=403)
    user = db.scalar(
        select(User).where(func.lower(User.username) == email, User.deleted_at.is_(None))
    )
    if user is None or user.status != 1:
        raise BusinessError("对应平台员工账号不存在或已禁用", status_code=403)

    now = datetime.now()
    sid = str(uuid4())
    refresh_jti = uuid4().hex
    expires_at = now + timedelta(days=get_admin_settings().jwt.refresh_expire_days)
    ip = get_client_ip(request)
    db.add(
        UserSession(
            sid=sid,
            user_id=user.id,
            refresh_jti=refresh_jti,
            ip=ip,
            user_agent=get_user_agent(request),
            login_at=now,
            last_active_at=now,
            expires_at=expires_at,
        )
    )
    user.last_login_at = now
    user.last_login_ip = ip
    db.add(
        LoginLog(
            user_id=user.id,
            username=user.username,
            ip=ip,
            user_agent=get_user_agent(request),
            status=1,
            message="从商户门户平台管理入口登录",
        )
    )
    db.commit()
    access_token, _ = create_access_token(user.id, sid)
    refresh_token, _ = create_refresh_token(user.id, sid, refresh_jti, expires_at)
    return success(
        {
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
    )
