from __future__ import annotations

import json
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import new_token
from app.core.db import get_db
from app.core.errors import AppError, bad_request, conflict, not_found
from app.gateway.auth import V2Context, require_v2
from app.models import Payment, Refund
from app.services.payments import (
    assert_payable,
    close_payment,
    create_payment,
    create_refund,
    get_refund,
    payment_by_merchant_order,
    payment_by_public_id,
    serialize_payment,
    serialize_refund,
)

router = APIRouter(prefix="/v1")

MERCHANT_NO_RE = re.compile(r"^[A-Za-z0-9._-]{4,64}$")


def _envelope(data: dict, status_code: int = 200, request_id: str | None = None) -> JSONResponse:
    return JSONResponse(
        {"request_id": request_id or new_token("req_", 10), "data": data},
        status_code=status_code,
    )


def _json_body(ctx: V2Context) -> dict:
    if not ctx.body:
        return {}
    try:
        data = json.loads(ctx.body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise bad_request("请求体不是有效的 JSON") from exc
    if not isinstance(data, dict):
        raise bad_request("请求体必须是 JSON 对象")
    return data


def _refund_view(refund, payment: Payment) -> dict:
    return {
        "refund_id": refund.public_id,
        "payment_id": payment.public_id,
        "merchant_refund_no": refund.merchant_refund_no,
        "status": refund.status,
        "amount": refund.amount,
        "currency": refund.currency,
        "reason": refund.reason,
        "failure_reason": refund.failure_reason,
        "created_at": refund.created_at.isoformat() + "Z",
        "completed_at": refund.completed_at.isoformat() + "Z" if refund.completed_at else None,
    }


def _owned_payment(db: Session, ctx: V2Context, payment_id: str) -> Payment:
    payment = payment_by_public_id(db, payment_id)
    if payment.app_id != ctx.publication.app_id:
        raise not_found("支付单不存在")
    return payment


@router.post("/payments")
async def create_v2_payment(
    request: Request,
    ctx: V2Context = Depends(require_v2),
    db: Session = Depends(get_db),
):
    payload = _json_body(ctx)
    order_no = payload.get("merchant_order_no")
    if not isinstance(order_no, str) or not MERCHANT_NO_RE.match(order_no):
        raise bad_request("merchant_order_no 需要为 4 到 64 位字母、数字或 ._-")
    amount = payload.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise bad_request("amount 必须是整数分")
    if amount <= 0 or amount > 100_000_000:
        raise bad_request("amount 超出允许范围")
    currency = payload.get("currency") or "CNY"
    if currency != "CNY":
        raise bad_request("首版仅支持 CNY")
    channel = payload.get("channel")
    if channel is not None and not isinstance(channel, str):
        raise bad_request("channel 格式不正确")
    description = str(payload.get("description") or "")[:200]
    expires_in = payload.get("expires_in") or 900
    if isinstance(expires_in, bool) or not isinstance(expires_in, int):
        raise bad_request("expires_in 必须是整数秒")
    if expires_in < 300 or expires_in > 7200:
        raise bad_request("expires_in 需要在 300 到 7200 秒之间")
    metadata = payload.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise bad_request("metadata 必须是对象")
    if any(not isinstance(k, str) or not isinstance(v, str) for k, v in metadata.items()):
        raise bad_request("metadata 只接受字符串键值")
    metadata_text = json.dumps(metadata, ensure_ascii=False) if metadata else ""
    if len(metadata_text.encode("utf-8")) > 2048:
        raise bad_request("metadata 不能超过 2KB")
    notify_url = payload.get("notify_url") or ""
    return_url = payload.get("return_url") or ""
    if not isinstance(notify_url, str) or not isinstance(return_url, str):
        raise bad_request("回调地址格式不正确")
    expected_notify = notify_url or str(ctx.snapshot.get("default_notify_url") or "")
    expected_return = return_url or str(ctx.snapshot.get("default_return_url") or "")
    existing = db.query(Payment).filter(
        Payment.app_id == ctx.publication.app_id,
        Payment.merchant_order_no == order_no,
    ).first()
    if existing is not None:
        if (
            existing.amount == amount
            and existing.currency == currency
            and existing.channel == channel
            and existing.description == description
            and existing.notify_url == expected_notify
            and existing.return_url == expected_return
            and existing.extra_data == metadata_text
        ):
            return _envelope(serialize_payment(existing, mode="v2"))
        raise conflict("相同商户订单号的内容不一致", "ORDER_NO_CONFLICT")
    assert_payable(ctx.publication)
    try:
        payment = create_payment(
            db,
            ctx.publication,
            merchant_order_no=order_no,
            amount=amount,
            currency=currency,
            description=description,
            api_mode="v2",
            channel=channel,
            notify_url=notify_url,
            return_url=return_url,
            extra_data=metadata_text,
            expires_in=expires_in,
        )
        db.commit()
    except AppError as exc:
        db.rollback()
        if exc.code == "ORDER_NO_EXISTS":
            existing = db.query(Payment).filter(
                Payment.app_id == ctx.publication.app_id,
                Payment.merchant_order_no == order_no,
            ).first()
            if (
                existing is not None
                and existing.amount == amount
                and existing.currency == currency
                and existing.channel == channel
                and existing.description == description
                and existing.notify_url == expected_notify
                and existing.return_url == expected_return
                and existing.extra_data == metadata_text
            ):
                return _envelope(serialize_payment(existing, mode="v2"))
            raise conflict("相同商户订单号的内容不一致", "ORDER_NO_CONFLICT") from exc
        raise
    return _envelope(serialize_payment(payment, mode="v2"), 201)


@router.get("/payments/{payment_id}")
async def get_v2_payment(
    payment_id: str,
    ctx: V2Context = Depends(require_v2),
    db: Session = Depends(get_db),
):
    payment = _owned_payment(db, ctx, payment_id)
    return _envelope(serialize_payment(payment, mode="v2"))


@router.get("/payments/by-order/{merchant_order_no}")
async def get_v2_payment_by_order(
    merchant_order_no: str,
    ctx: V2Context = Depends(require_v2),
    db: Session = Depends(get_db),
):
    try:
        payment = payment_by_merchant_order(
            db, ctx.publication.app_id, merchant_order_no
        )
    except AppError as exc:
        raise not_found("支付单不存在") from exc
    return _envelope(serialize_payment(payment, mode="v2"))


@router.post("/payments/{payment_id}/close")
async def close_v2_payment(
    payment_id: str,
    ctx: V2Context = Depends(require_v2),
    db: Session = Depends(get_db),
):
    payment = _owned_payment(db, ctx, payment_id)
    payment = close_payment(db, payment)
    db.commit()
    status = 202 if payment.status == "closing" else 200
    return _envelope(serialize_payment(payment, mode="v2"), status)


@router.post("/payments/{payment_id}/refunds")
async def create_v2_refund(
    payment_id: str,
    ctx: V2Context = Depends(require_v2),
    db: Session = Depends(get_db),
):
    payload = _json_body(ctx)
    payment = _owned_payment(db, ctx, payment_id)
    amount = payload.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise bad_request("退款 amount 必须是大于零的整数分")
    refund_no = payload.get("merchant_refund_no")
    if not isinstance(refund_no, str) or not MERCHANT_NO_RE.match(refund_no):
        raise bad_request("merchant_refund_no 格式不正确")
    reason = str(payload.get("reason") or "")[:300]
    existing = db.scalars(
        select(Refund).where(
            Refund.app_id == ctx.publication.app_id,
            Refund.merchant_refund_no == refund_no,
        )
    ).first()
    if existing is not None:
        if existing.payment_id == payment.id and existing.amount == amount:
            return JSONResponse(
                {"request_id": new_token("req_", 10), "data": _refund_view(existing, payment)}
            )
        raise conflict("商户退款号已用于另一笔退款", "REFUND_NO_CONFLICT")
    refund = create_refund(
        db,
        payment,
        amount=amount,
        reason=reason,
        merchant_refund_no=refund_no,
    )
    db.commit()
    return JSONResponse(
        {"request_id": new_token("req_", 10), "data": _refund_view(refund, payment)},
        status_code=201,
    )


@router.get("/refunds/{refund_id}")
async def get_v2_refund(
    refund_id: str,
    ctx: V2Context = Depends(require_v2),
    db: Session = Depends(get_db),
):
    refund = get_refund(db, refund_id)
    if refund.app_id != ctx.publication.app_id:
        raise not_found("退款单不存在")
    payment = payment_by_public_id(db, db.get(Payment, refund.payment_id).public_id)
    return _envelope(_refund_view(refund, payment))
