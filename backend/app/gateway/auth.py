from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import quote

from fastapi import Depends, Request
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.crypto import decrypt_secret
from app.core.db import get_db
from app.core.errors import AppError
from app.core.timeutil import now_utc
from app.models import ApiNonce, AppPublication
from app.services.payments import get_publication_by_v2_key, snapshot_of


@dataclass
class V2Context:
    publication: AppPublication
    snapshot: dict
    secret: str
    body: bytes


def canonical_query(request: Request) -> str:
    pairs: list[tuple[str, str]] = []
    for key, value in request.query_params.multi_items():
        pairs.append((key, value))
    pairs.sort(key=lambda item: (item[0].encode("utf-8"), item[1].encode("utf-8")))
    return "&".join(
        quote(key, safe="-_.~") + "=" + quote(value, safe="-_.~") for key, value in pairs
    )


async def require_v2(request: Request, db: Session = Depends(get_db)) -> V2Context:
    headers = request.headers
    app_id = headers.get("x-key-id") or ""
    timestamp = headers.get("x-timestamp") or ""
    nonce = headers.get("x-nonce") or ""
    supplied = headers.get("x-signature") or ""
    if not app_id or not timestamp or not nonce or not supplied:
        raise AppError(401, "UNAUTHORIZED", "缺少签名请求头")
    publication = get_publication_by_v2_key(db, app_id)
    if publication is None or publication.app_status != "active":
        raise AppError(401, "UNAUTHORIZED", "应用凭据无效")
    try:
        ts = int(timestamp)
    except ValueError as exc:
        raise AppError(401, "TIMESTAMP_INVALID", "请求时间格式不正确") from exc
    if abs(int(time.time()) - ts) > 300:
        raise AppError(401, "TIMESTAMP_INVALID", "请求时间超出允许范围，请校准时钟后重试")
    if not 16 <= len(nonce) <= 80:
        raise AppError(401, "INVALID_REQUEST", "随机数长度不正确")
    body = await request.body()
    if len(body) > 1_048_576:
        raise AppError(413, "REQUEST_TOO_LARGE", "请求体过大")
    digest = hashlib.sha256(body).hexdigest()
    signing = "\n".join(
        [
            request.method.upper(),
            request.url.path,
            canonical_query(request),
            timestamp,
            nonce,
            digest,
        ]
    )
    snapshot = snapshot_of(publication)
    secret = decrypt_secret(snapshot.get("v2_secret_enc"))
    expected = hmac.new(secret.encode("utf-8"), signing.encode("utf-8"), hashlib.sha256).hexdigest()
    if not supplied or not hmac.compare_digest(supplied.lower(), expected):
        raise AppError(401, "SIGNATURE_INVALID", "请求签名校验失败")
    now = now_utc()
    db.add(
        ApiNonce(
            app_id=publication.app_id,
            nonce=nonce,
            created_at=now,
            expires_at=now + timedelta(minutes=11),
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(401, "NONCE_REUSED", "请求随机数已使用，请重新签名") from exc
    return V2Context(publication=publication, snapshot=snapshot, secret=secret, body=body)


def cleanup_nonces(db: Session) -> None:
    db.execute(delete(ApiNonce).where(ApiNonce.expires_at < now_utc() - timedelta(minutes=1)))

