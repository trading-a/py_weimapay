from __future__ import annotations

import base64
import io
import json
from datetime import timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import qrcode
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_secret
from app.core.db import get_db
from app.core.errors import AppError, conflict
from app.core.timeutil import now_utc
from app.models import AppPublication, Payment
from app.services.payments import (
    amount_text,
    confirm_payment,
    get_active_attempt,
    signed_return_url,
    pay_url,
    payment_for_checkout,
    serialize_attempt,
    snapshot_of,
    start_attempt,
)

router = APIRouter(prefix="/c")
assets_router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
STATIC_DIR = Path(__file__).resolve().parent / "static"


def _qr_data_url(text: str) -> str:
    try:
        image = qrcode.make(text)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
    except Exception:  # noqa: BLE001 - 过长或不可编码的收款码内容按页面错误提示处理
        return ""
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _channels_for(payment: Payment, publication: AppPublication) -> list[dict]:
    channels = snapshot_of(publication).get("channels", [])
    if payment.channel:
        return [c for c in channels if c["code"] == payment.channel]
    if payment.channel_type:
        return [c for c in channels if int(c.get("channel_type") or 0) == payment.channel_type]
    return channels


def _channel_label(payment: Payment, publication: AppPublication) -> str:
    channels = _channels_for(payment, publication)
    if channels:
        return str(channels[0].get("display_name") or "扫码支付")
    return "扫码支付"


def _local_time_text(value) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZoneInfo(get_settings().timezone)).strftime("%Y-%m-%d %H:%M:%S")


def _open_app_url(payment: Payment, payload: dict) -> str:
    if payload.get("kind") != "personal_qr":
        return ""
    content = str(payload.get("content") or "").strip()
    if payment.channel_type == 1:
        return "weixin://"
    if payment.channel_type == 4:
        return "mqqapi://"
    if payment.channel_type == 2:
        if content.startswith("alipays://"):
            return content
        parts = urlsplit(content)
        host = (parts.hostname or "").lower()
        if parts.scheme == "https" and (host == "alipay.com" or host.endswith(".alipay.com")):
            return content
    return ""


def _render(
    request: Request,
    db: Session,
    payment: Payment,
    publication: AppPublication,
    error: str = "",
):
    attempt = get_active_attempt(db, payment)
    payload = {}
    if attempt and attempt.pay_payload:
        try:
            payload = json.loads(attempt.pay_payload)
        except ValueError:
            payload = {}
    qr = ""
    if attempt and attempt.status == "requires_action":
        if payload.get("kind") == "personal_qr":
            qr = _qr_data_url(str(payload.get("content") or ""))
            if not qr:
                error = error or "收款二维码内容无效，请联系商户重新配置"
        else:
            qr = _qr_data_url(pay_url(payment))
    beneficiary_merchant_name = ""
    if payment.business_type == "recharge":
        try:
            beneficiary_merchant_name = str(
                json.loads(payment.extra_data or "{}").get("beneficiary_merchant_name") or ""
            )
        except (TypeError, ValueError):
            beneficiary_merchant_name = ""
    return_url_signed = ""
    if payment.status == "succeeded" and payment.return_url:
        key = decrypt_secret(snapshot_of(publication).get("key_enc"))
        return_url_signed = signed_return_url(payment, publication, key)
    expires_in = max(0, int((payment.expires_at - now_utc()).total_seconds()))
    return templates.TemplateResponse(
        request=request,
        name="checkout.html",
        context={
            "payment": payment,
            "publication": publication,
            "attempt": attempt,
            "attempt_data": payload,
            "attempt_view": serialize_attempt(attempt) if attempt else None,
            "amount_text": amount_text(payment.amount),
            "order_amount_text": amount_text(payment.order_amount),
            "channels": _channels_for(payment, publication),
            "channel_label": _channel_label(payment, publication),
            "created_at_text": _local_time_text(payment.created_at),
            "qr_data_url": qr,
            "pay_url": pay_url(payment),
            "error": error,
            "test_mode": get_settings().env != "production" and bool(attempt and attempt.provider == "test"),
            "return_url_signed": return_url_signed,
            "open_app_url": _open_app_url(payment, payload),
            "expires_in": expires_in,
            "site_name": get_settings().site_name,
            "is_recharge": payment.business_type == "recharge",
            "beneficiary_merchant_name": beneficiary_merchant_name,
        },
    )


@router.get("/{token}", response_class=HTMLResponse)
def checkout_page(token: str, request: Request, db: Session = Depends(get_db)):
    try:
        payment = payment_for_checkout(db, token)
    except AppError:
        return templates.TemplateResponse(
            request=request,
            name="checkout_error.html",
            context={"message": "收银台链接无效或已失效", "site_name": get_settings().site_name},
            status_code=404,
        )
    publication = db.get(AppPublication, payment.app_id)
    if publication is None:
        return templates.TemplateResponse(
            request=request,
            name="checkout_error.html",
            context={"message": "支付配置不可用", "site_name": get_settings().site_name},
            status_code=404,
        )
    return _render(request, db, payment, publication)


@router.get("/{token}/status")
def checkout_status(token: str, db: Session = Depends(get_db)):
    try:
        payment = payment_for_checkout(db, token)
    except AppError:
        return JSONResponse({"detail": "收银台链接无效或已失效"}, status_code=404)
    publication = db.get(AppPublication, payment.app_id)
    redirect_url = ""
    if payment.status == "succeeded" and publication is not None:
        key = decrypt_secret(snapshot_of(publication).get("key_enc"))
        redirect_url = signed_return_url(payment, publication, key)
    response = JSONResponse(
        {
            "status": payment.status,
            "redirect_url": redirect_url,
            "expires_in": max(
                0, int((payment.expires_at - now_utc()).total_seconds())
            ),
        }
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/{token}/start")
def start_checkout(
    token: str,
    request: Request,
    channel: str = Form(""),
    db: Session = Depends(get_db),
):
    try:
        payment = payment_for_checkout(db, token)
        publication = db.get(AppPublication, payment.app_id)
        if publication is None:
            raise AppError(404, "NOT_FOUND", "支付配置不存在")
        try:
            if payment.channel:
                attempt = start_attempt(
                    db, payment, publication, channel_code=payment.channel
                )
            elif payment.channel_type:
                attempt = start_attempt(db, payment, publication, channel_type=payment.channel_type)
            else:
                code = channel
                if not code:
                    raise AppError(400, "CHANNEL_REQUIRED", "请选择支付方式")
                attempt = start_attempt(db, payment, publication, channel_code=code)
            db.commit()
            return RedirectResponse(url=f"/c/{token}", status_code=303)
        except AppError as exc:
            db.rollback()
            payment = payment_for_checkout(db, token)
            return _render(request, db, payment, publication, exc.message)
    except AppError as exc:
        return templates.TemplateResponse(
            request=request,
            name="checkout_error.html",
            context={"message": exc.message, "site_name": get_settings().site_name},
            status_code=exc.status_code,
        )


@router.post("/{token}/simulate-success")
def simulate_success(token: str, db: Session = Depends(get_db)):
    payment = payment_for_checkout(db, token)
    publication = db.get(AppPublication, payment.app_id)
    if publication is None:
        raise AppError(404, "NOT_FOUND", "支付配置不存在")
    if get_settings().production or get_settings().env.lower() == "production":
        raise AppError(403, "NOT_ALLOWED", "生产环境不能模拟支付成功")
    attempt = get_active_attempt(db, payment)
    if attempt is None or attempt.provider != "test" or attempt.status != "requires_action":
        raise conflict("当前没有可完成的测试支付")
    payment = confirm_payment(
        db,
        payment,
        provider_transaction_id="test_" + attempt.public_id,
        amount=attempt.amount,
        currency=attempt.currency,
        attempt_public_id=attempt.public_id,
    )
    db.commit()
    db.refresh(payment)
    if payment.return_url:
        key = decrypt_secret(snapshot_of(publication).get("key_enc"))
        target = signed_return_url(payment, publication, key)
        if target:
            return RedirectResponse(url=target, status_code=303)
    return RedirectResponse(url=f"/c/{token}?paid=1", status_code=303)


@assets_router.get("/static/checkout.css", include_in_schema=False)
def checkout_css():
    return FileResponse(
        STATIC_DIR / "checkout.css",
        media_type="text/css; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@assets_router.get("/static/checkout.js", include_in_schema=False)
def checkout_javascript():
    return FileResponse(
        STATIC_DIR / "checkout.js",
        media_type="application/javascript; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )
