from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import qrcode
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_secret
from app.core.db import get_db
from app.core.errors import AppError, conflict
from app.models import AppPublication, Payment
from app.services.payments import (
    amount_text,
    confirm_payment,
    get_active_attempt,
    legacy_return_url,
    pay_url,
    payment_for_checkout,
    serialize_attempt,
    snapshot_of,
    start_attempt,
)

router = APIRouter(prefix="/c")
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))


def _qr_data_url(text: str) -> str:
    image = qrcode.make(text)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _channels_for(payment: Payment, publication: AppPublication) -> list[dict]:
    channels = snapshot_of(publication).get("channels", [])
    if payment.channel:
        return [c for c in channels if c["code"] == payment.channel]
    if payment.legacy_type:
        return [c for c in channels if int(c.get("legacy_type") or 0) == payment.legacy_type]
    return channels


def _render(request: Request, db: Session, payment: Payment, publication: AppPublication, error: str = ""):
    attempt = get_active_attempt(db, payment)
    payload = {}
    if attempt and attempt.pay_payload:
        try:
            payload = json.loads(attempt.pay_payload)
        except ValueError:
            payload = {}
    qr = _qr_data_url(pay_url(payment)) if attempt and attempt.status == "requires_action" else ""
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
            "channels": _channels_for(payment, publication),
            "qr_data_url": qr,
            "pay_url": pay_url(payment),
            "error": error,
            "test_mode": get_settings().env != "production" and bool(attempt and attempt.provider == "test"),
            "site_name": get_settings().site_name,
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
            if payment.legacy_type:
                attempt = start_attempt(db, payment, publication, legacy_type=payment.legacy_type)
            else:
                code = payment.channel or channel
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
        if payment.api_mode == "legacy":
            key = decrypt_secret(snapshot_of(publication).get("legacy_key_enc"))
            target = legacy_return_url(payment, publication, key)
        else:
            target = payment.return_url
        if target:
            return RedirectResponse(url=target, status_code=303)
    return RedirectResponse(url=f"/c/{token}?paid=1", status_code=303)

