from __future__ import annotations

import hashlib
import hmac
import json
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.crypto import decrypt_secret
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.timeutil import now_utc
from app.gateway.interface import _read_params
from app.models import AppPublication, AppPushLog, NotificationJob, Payment, PaymentAttempt
from app.services.payments import (
    ACTIVE_PAYMENT_STATUSES,
    confirm_payment,
    get_publication_by_mid,
    money_from_decimal,
    snapshot_of,
)

router = APIRouter()


def _interface_response(code: int, message: str) -> JSONResponse:
    # 兼容旧 APK：旧网关业务错误也返回 HTTP 200，使用 code=-1 表示失败。
    return JSONResponse({"code": code, "msg": message, "data": None})


def _timestamp_seconds(raw: str) -> int | None:
    """旧 APK 发 13 位毫秒，新调用方发 10 位秒；签名始终使用原始字符串。"""
    if not raw.isdigit():
        return None
    if len(raw) == 13:
        return int(raw) // 1000
    if len(raw) == 10:
        return int(raw)
    return None


def _request_headers(request: Request) -> dict[str, str]:
    hidden = {"cookie", "authorization", "proxy-authorization"}
    return {
        name: value
        for name, value in request.headers.items()
        if name.lower() not in hidden
    }


@router.api_route("/appPush", methods=["GET", "POST"])
async def app_push(request: Request, db: Session = Depends(get_db)):
    """接收移动 App 收款监控上报，确认待支付单并触发商户异步通知。

    兼容协议：id=旧接入号、t=时间戳、type=旧渠道类型、price=金额、
    sign=md5(type + price + t + 旧通信密钥)。GET/POST 表单均可。
    每条请求都会写入 pay_app_push_logs，包括验签失败、无订单和异常。
    """
    started_at = now_utc()
    started_perf = time.perf_counter()
    raw_body = (await request.body()).decode("utf-8", "replace")
    try:
        params = await _read_params(request)
        parse_error = ""
    except Exception as exc:
        params = {}
        parse_error = str(exc)[:500]

    mid = str(params.get("id") or "").strip()
    type_text = str(params.get("type") or "")
    price_text = str(params.get("price") or "")
    timestamp_text = str(params.get("t") or "")
    supplied_sign = str(params.get("sign") or "").lower()
    try:
        channel_type = int(type_text)
    except (TypeError, ValueError):
        channel_type = None

    publication: AppPublication | None = None
    merchant_id: int | None = None
    app_id: int | None = None
    payment_id: int | None = None
    notification_job_id: int | None = None
    outcome = "error"
    response_code = -1
    message = "处理异常"

    try:
        if parse_error:
            outcome, message = "invalid_request", parse_error
        elif not mid:
            outcome, message = "merchant_not_found", "商户号不存在"
        else:
            publication = get_publication_by_mid(db, mid)
            if publication is None:
                outcome, message = "merchant_not_found", "商户号不存在"
            else:
                merchant_id = publication.merchant_id
                app_id = publication.app_id
                key = decrypt_secret(snapshot_of(publication).get("key_enc"))
                expected = hashlib.md5(
                    (type_text + price_text + timestamp_text + key).encode("utf-8")
                ).hexdigest()
                if not supplied_sign or not hmac.compare_digest(supplied_sign, expected):
                    outcome, message = "signature_invalid", "签名校验不通过"
                else:
                    pushed_at = _timestamp_seconds(timestamp_text)
                    if pushed_at is None:
                        outcome, message = "invalid_params", "时间戳无效"
                    elif abs(int(time.time()) - pushed_at) > get_settings().app_push_timestamp_tolerance_seconds:
                        outcome, message = "timestamp_invalid", "时间戳超出允许范围"
                    elif channel_type not in {1, 2, 4}:
                        outcome, message = "invalid_params", "支付方式错误"
                    else:
                        try:
                            amount = money_from_decimal(price_text)
                        except AppError as exc:
                            outcome, message = "invalid_params", exc.message
                        else:
                            payment = db.scalar(
                                select(Payment)
                                .join(
                                    PaymentAttempt,
                                    PaymentAttempt.public_id == Payment.active_attempt_id,
                                )
                                .where(
                                    Payment.app_id == publication.app_id,
                                    Payment.amount == amount,
                                    Payment.channel_type == channel_type,
                                    Payment.status.in_(list(ACTIVE_PAYMENT_STATUSES)),
                                    PaymentAttempt.provider == "personal_qr",
                                )
                                .order_by(Payment.id.asc())
                                .limit(1)
                            )
                            if payment is None:
                                outcome, message = "no_order", "无可支付订单"
                            else:
                                payment_id = payment.id
                                try:
                                    payment = confirm_payment(
                                        db,
                                        payment,
                                        provider_transaction_id="apppush:" + (payment.active_attempt_id or ""),
                                        amount=amount,
                                        currency="CNY",
                                        attempt_public_id=payment.active_attempt_id,
                                    )
                                    db.flush()
                                    notification_job_id = db.scalar(
                                        select(NotificationJob.id)
                                        .where(NotificationJob.payment_id == payment.id)
                                        .order_by(desc(NotificationJob.id))
                                        .limit(1)
                                    )
                                    db.commit()
                                    outcome, message = "accepted", "成功"
                                    response_code = 1
                                except AppError as exc:
                                    db.rollback()
                                    outcome, message = "payment_conflict", exc.message
    except Exception as exc:
        db.rollback()
        outcome, message = "error", f"{type(exc).__name__}: {exc}"[:500]

    response_body = {"code": response_code, "msg": message, "data": None}
    finished_at = now_utc()
    elapsed_ms = max(0, int((time.perf_counter() - started_perf) * 1000))
    db.add(
        AppPushLog(
            mid=mid[:80],
            channel_type=channel_type,
            price_text=price_text[:32],
            timestamp_text=timestamp_text[:32],
            outcome=outcome,
            success=response_code == 1,
            response_code=response_code,
            message=message[:500],
            request_method=request.method,
            request_url=str(request.url)[:800],
            client_ip=(request.client.host if request.client else "") or "",
            request_headers=json.dumps(_request_headers(request), ensure_ascii=False),
            request_params=json.dumps(params, ensure_ascii=False),
            request_body=raw_body,
            response_body=json.dumps(response_body, ensure_ascii=False),
            duration_ms=elapsed_ms,
            merchant_id=merchant_id,
            app_id=app_id,
            payment_id=payment_id,
            notification_job_id=notification_job_id,
            created_at=finished_at,
        )
    )
    db.commit()
    return _interface_response(response_code, message)


@router.get("/appHeart")
async def app_heart(request: Request, db: Session = Depends(get_db)):
    """兼容旧监控端心跳；只做验签和校时，不参与支付确认。"""
    try:
        params = await _read_params(request)
    except Exception as exc:
        return JSONResponse(str(exc)[:500])
    mid = str(params.get("id") or "").strip()
    publication = get_publication_by_mid(db, mid) if mid else None
    if publication is None:
        return JSONResponse("无商户号！")
    key = decrypt_secret(snapshot_of(publication).get("key_enc"))
    timestamp_text = str(params.get("t") or "")
    supplied_sign = str(params.get("sign") or "").lower()
    expected = hashlib.md5((timestamp_text + key).encode("utf-8")).hexdigest()
    if not supplied_sign or not hmac.compare_digest(supplied_sign, expected):
        return JSONResponse("签名校验不通过")
    pushed_at = _timestamp_seconds(timestamp_text)
    if pushed_at is None:
        return JSONResponse("时间戳无效")
    if abs(int(time.time()) - pushed_at) > get_settings().app_push_timestamp_tolerance_seconds:
        return JSONResponse("时间戳超出允许范围")
    return JSONResponse("监控心跳正常！")
