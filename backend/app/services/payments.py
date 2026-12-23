from __future__ import annotations

import calendar
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import checkout_token, decrypt_secret, new_token
from app.core.errors import AppError, bad_request, conflict, not_found
from app.core.timeutil import iso_utc, now_utc
from app.models import (
    AppPublication,
    NotificationJob,
    Payment,
    PaymentAttempt,
    Refund,
)
from app.services.providers import get_provider
from app.services.urls import validate_callback_url

ACTIVE_PAYMENT_STATUSES = {
    "pending",
    "requires_action",
    "processing",
    "closing",
}
PAYABLE_STATUSES = ACTIVE_PAYMENT_STATUSES | {"expired"}
SUCCESS_EVENT = "payment.succeeded"
REFUND_SUCCESS_EVENT = "refund.succeeded"
REFUND_FAILED_EVENT = "refund.failed"


def snapshot_of(publication: AppPublication) -> dict:
    return json.loads(publication.snapshot)


def get_publication_by_legacy_mid(db: Session, mid: str) -> AppPublication | None:
    return db.scalar(select(AppPublication).where(AppPublication.legacy_mid == str(mid)))


def get_publication_by_app_id(db: Session, app_public_id: str) -> AppPublication | None:
    return db.scalar(select(AppPublication).where(AppPublication.app_public_id == app_public_id))


def get_publication_by_v2_key(db: Session, key_id: str) -> AppPublication | None:
    return db.scalar(select(AppPublication).where(AppPublication.v2_key_id == key_id))


def assert_payable(publication: AppPublication) -> None:
    if publication.app_status != "active":
        raise conflict("该应用已停用", "APP_DISABLED")
    if publication.merchant_status != "active":
        raise conflict("商户尚未通过审核或已被暂停", "MERCHANT_UNAVAILABLE")
    settings = get_settings()
    channels = snapshot_of(publication).get("channels", [])
    if settings.production:
        if not settings.production_payments_enabled:
            raise conflict("生产收款尚未开启", "PAYMENTS_DISABLED")
        if not channels or all(c.get("provider") == "test" for c in channels):
            raise conflict("尚未配置正式支付渠道", "CHANNEL_UNAVAILABLE")


def money_from_decimal(value: str) -> int:
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise bad_request("金额格式不正确") from exc
    if amount <= 0:
        raise bad_request("金额必须大于零")
    if amount.as_tuple().exponent < -2:
        raise bad_request("金额最多保留两位小数")
    if amount > Decimal("1000000"):
        raise bad_request("金额超出单笔限制")
    return int(amount * 100)


def amount_text(amount: int) -> str:
    return f"{amount // 100}.{amount % 100:02d}"


def fee_for(amount: int, bps: int) -> int:
    # 四舍五入到分，数量级在安全整数范围内。
    return (amount * bps + 5000) // 10000


def _order_no(db: Session) -> str:
    tz = ZoneInfo(get_settings().timezone)
    prefix = datetime.now(tz).strftime("%Y%m%d%H%M%S")
    for _ in range(30):
        order_no = prefix + "".join(str(secrets.randbelow(10)) for _ in range(4))
        if db.scalar(select(Payment.id).where(Payment.order_no == order_no)) is None:
            return order_no
    raise RuntimeError("无法生成唯一订单号")


def create_payment(
    db: Session,
    publication: AppPublication,
    *,
    merchant_order_no: str,
    amount: int,
    currency: str,
    description: str,
    api_mode: str,
    channel: str | None = None,
    legacy_type: int | None = None,
    param: str = "",
    notify_url: str = "",
    return_url: str = "",
    extra_data: str = "",
    expires_in: int | None = None,
) -> Payment:
    merchant_order_no = (merchant_order_no or "").strip()
    if not merchant_order_no or len(merchant_order_no) > 128:
        raise bad_request("商户订单号不能为空且不能超过 128 个字符")
    if amount <= 0:
        raise bad_request("金额必须大于零")
    if currency != "CNY":
        raise bad_request("首版仅支持 CNY")
    snap = snapshot_of(publication)
    channels = snap.get("channels", [])
    if channel:
        allowed = [c for c in channels if c["code"] == channel]
        if not allowed:
            raise conflict("该支付方式不可用", "CHANNEL_UNAVAILABLE")
    elif legacy_type is not None:
        if not any(int(c.get("legacy_type") or 0) == legacy_type for c in channels):
            raise conflict("该支付方式不可用", "CHANNEL_UNAVAILABLE")
    elif not channels:
        raise conflict("商户未配置可用支付渠道", "CHANNEL_UNAVAILABLE")
    existing = db.scalar(
        select(Payment).where(
            Payment.app_id == publication.app_id,
            Payment.merchant_order_no == merchant_order_no,
        )
    )
    if existing:
        raise conflict("商户订单号已存在", "ORDER_NO_EXISTS")
    domains = snap.get("allowed_domains", [])
    notify_url = validate_callback_url(notify_url or snap.get("default_notify_url", ""), domains)
    return_url = validate_callback_url(return_url or snap.get("default_return_url", ""), domains)
    if expires_in is None:
        expires_in = int(snap.get("legacy_timeout_minutes", 5)) * 60
        if api_mode == "v2":
            expires_in = 900
    if expires_in < 60 or expires_in > 86400:
        raise bad_request("支付有效期必须在 60 到 86400 秒之间")
    now = now_utc()
    payment = Payment(
        public_id=new_token("pay_", 14),
        order_no=_order_no(db),
        merchant_id=publication.merchant_id,
        app_id=publication.app_id,
        app_public_id=publication.app_public_id,
        merchant_order_no=merchant_order_no,
        param=param[:500],
        description=description[:200],
        amount=amount,
        currency=currency,
        status="pending",
        channel=channel,
        legacy_type=legacy_type,
        api_mode=api_mode,
        notify_url=notify_url,
        return_url=return_url,
        extra_data=extra_data,
        fee_bps=int(snap.get("fee_bps", 0)),
        version=0,
        expires_at=now + timedelta(seconds=expires_in),
        created_at=now,
        updated_at=now,
    )
    db.add(payment)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("商户订单号已存在", "ORDER_NO_EXISTS") from exc
    return payment


def payment_by_public_id(db: Session, payment_id: str) -> Payment:
    payment = db.scalar(select(Payment).where(Payment.public_id == payment_id))
    if payment is None:
        raise not_found("支付单不存在")
    return payment


def payment_by_order_no(db: Session, order_no: str) -> Payment:
    payment = db.scalar(select(Payment).where(Payment.order_no == order_no))
    if payment is None:
        raise not_found("支付单不存在")
    return payment


def payment_by_merchant_order(db: Session, app_id: int, order_no: str) -> Payment:
    payment = db.scalar(
        select(Payment).where(Payment.app_id == app_id, Payment.merchant_order_no == order_no)
    )
    if payment is None:
        raise not_found("支付单不存在")
    return payment


def payment_for_checkout(db: Session, token: str) -> Payment:
    from app.core.crypto import verify_checkout_token

    public_id = verify_checkout_token(token)
    if not public_id:
        raise not_found("收银台链接无效")
    return payment_by_public_id(db, public_id)


def pay_url(payment: Payment) -> str:
    return (
        get_settings().gateway_public_url.rstrip("/")
        + "/c/"
        + checkout_token(payment.public_id)
    )


def legacy_state(payment: Payment) -> int:
    if payment.status == "succeeded":
        return 1 if payment.notify_acknowledged else 2
    if payment.status in {"failed", "canceled", "expired"}:
        return -1
    return 0


def legacy_fields(payment: Payment, publication: AppPublication) -> dict:
    return {
        "payId": payment.merchant_order_no,
        "orderId": payment.order_no,
        "payType": payment.legacy_type or 0,
        "price": amount_text(payment.amount),
        "reallyPrice": amount_text(payment.amount),
        "payUrl": pay_url(payment),
        "isAuto": 0,
        "state": legacy_state(payment),
        "timeOut": int(snapshot_of(publication).get("legacy_timeout_minutes", 5)),
        "date": int(calendar.timegm(payment.created_at.timetuple())),
    }


def legacy_sign(params: dict, key: str) -> str:
    raw = (
        str(params.get("mid", ""))
        + str(params.get("payId", ""))
        + str(params.get("param", ""))
        + str(params.get("type", ""))
        + str(params.get("price", ""))
        + str(params.get("reallyPrice", ""))
        + key
    )
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _append_query(url: str, params: dict) -> str:
    parts = urlsplit(url)
    extra = urlencode(params)
    query = parts.query + ("&" if parts.query and extra else "") + extra
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def legacy_callback_params(
    payment: Payment, publication: AppPublication, key: str
) -> dict[str, str]:
    price = amount_text(payment.amount)
    params = {
        "mid": str(publication.legacy_mid or ""),
        "payId": payment.merchant_order_no,
        "param": payment.param,
        "type": str(payment.legacy_type or ""),
        "price": price,
        "reallyPrice": price,
    }
    params["sign"] = legacy_sign(params, key)
    return params


def legacy_callback_url(
    payment: Payment, publication: AppPublication, key: str
) -> str:
    if not payment.notify_url:
        return ""
    return _append_query(payment.notify_url, legacy_callback_params(payment, publication, key))


def legacy_return_url(
    payment: Payment, publication: AppPublication, key: str
) -> str:
    if not payment.return_url:
        return ""
    return _append_query(payment.return_url, legacy_callback_params(payment, publication, key))


def serialize_payment(payment: Payment, *, mode: str = "console") -> dict:
    common = {
        "payment_id": payment.public_id,
        "order_no": payment.order_no,
        "merchant_order_no": payment.merchant_order_no,
        "description": payment.description,
        "amount": payment.amount,
        "currency": payment.currency,
        "status": payment.status,
        "channel": payment.channel,
        "legacy_type": payment.legacy_type,
        "api_mode": payment.api_mode,
        "fee_amount": payment.fee_amount,
        "refunded_amount": payment.refunded_amount,
        "refund_pending_amount": payment.refund_pending_amount,
        "notify_acknowledged": payment.notify_acknowledged,
        "created_at": iso_utc(payment.created_at),
        "updated_at": iso_utc(payment.updated_at),
        "expires_at": iso_utc(payment.expires_at),
        "paid_at": iso_utc(payment.paid_at),
        "finalized_at": iso_utc(payment.finalized_at),
    }
    if mode == "console":
        return {
            "id": payment.id,
            **common,
            "merchant_id": payment.merchant_id,
            "app_id": payment.app_public_id,
        }
    return {
        **common,
        "channel": payment.channel,
        "checkout_url": pay_url(payment) if payment.status in PAYABLE_STATUSES else None,
        "metadata": json.loads(payment.extra_data) if payment.extra_data else {},
    }


def serialize_attempt(attempt: PaymentAttempt) -> dict:
    return {
        "attempt_id": attempt.public_id,
        "channel": attempt.channel,
        "provider": attempt.provider,
        "status": attempt.status,
        "amount": attempt.amount,
        "created_at": iso_utc(attempt.created_at),
        "completed_at": iso_utc(attempt.completed_at),
        "error": attempt.error_message,
    }


def serialize_refund(refund: Refund) -> dict:
    return {
        "refund_id": refund.public_id,
        "payment_id": refund.payment_id,
        "merchant_id": refund.merchant_id,
        "merchant_refund_no": refund.merchant_refund_no,
        "amount": refund.amount,
        "currency": refund.currency,
        "status": refund.status,
        "reason": refund.reason,
        "failure_reason": refund.failure_reason,
        "created_at": iso_utc(refund.created_at),
        "completed_at": iso_utc(refund.completed_at),
    }


def get_active_attempt(db: Session, payment: Payment) -> PaymentAttempt | None:
    if not payment.active_attempt_id:
        return None
    return db.scalar(
        select(PaymentAttempt).where(PaymentAttempt.public_id == payment.active_attempt_id)
    )


def select_channel(
    publication: AppPublication,
    *,
    channel_code: str | None = None,
    legacy_type: int | None = None,
) -> dict:
    channels = snapshot_of(publication).get("channels", [])
    if channel_code:
        for item in channels:
            if item["code"] == channel_code:
                return item
        raise conflict("该支付方式不可用", "CHANNEL_UNAVAILABLE")
    if legacy_type is not None:
        for item in channels:
            if int(item.get("legacy_type") or 0) == legacy_type:
                return item
        raise conflict("该支付方式不可用", "CHANNEL_UNAVAILABLE")
    if not channels:
        raise conflict("商户未配置可用支付渠道", "CHANNEL_UNAVAILABLE")
    return channels[0]


def start_attempt(
    db: Session,
    payment: Payment,
    publication: AppPublication,
    *,
    channel_code: str | None = None,
    legacy_type: int | None = None,
) -> PaymentAttempt:
    db.refresh(payment)
    existing = get_active_attempt(db, payment)
    if existing is not None:
        return existing
    if payment.active_attempt_id:
        raise conflict("支付单正在处理其他尝试", "PAYMENT_BUSY")
    if payment.status not in {"pending", "requires_action"}:
        raise conflict("当前支付状态不能发起支付", "PAYMENT_STATE_CONFLICT")
    if now_utc() >= payment.expires_at:
        payment.status = "expired"
        payment.finalized_at = now_utc()
        payment.version += 1
        db.flush()
        raise conflict("支付单已过期", "PAYMENT_EXPIRED")
    channel = select_channel(
        publication, channel_code=channel_code, legacy_type=legacy_type
    )
    provider = get_provider(channel["provider"])
    if get_settings().production and channel["provider"] == "test":
        raise conflict("测试渠道不能用于生产收款", "CHANNEL_UNAVAILABLE")
    attempt_public = new_token("att_", 10)
    now = now_utc()
    updated = db.execute(
        update(Payment)
        .where(
            Payment.id == payment.id,
            Payment.active_attempt_id.is_(None),
            Payment.status == "pending",
            Payment.version == payment.version,
        )
        .values(
            active_attempt_id=attempt_public,
            status="requires_action",
            channel=channel["code"],
            version=payment.version + 1,
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if updated.rowcount != 1:
        db.refresh(payment)
        existing = get_active_attempt(db, payment)
        if existing:
            return existing
        raise conflict("支付状态已变化，请刷新后重试", "PAYMENT_STATE_CONFLICT")
    db.refresh(payment)
    attempt = PaymentAttempt(
        public_id=attempt_public,
        payment_id=payment.id,
        provider=provider.name,
        channel=channel["code"],
        status="requires_action",
        amount=payment.amount,
        currency=payment.currency,
        merchant_ref=f"{payment.public_id}:{attempt_public}"[:80],
        expires_at=payment.expires_at,
        created_at=now,
        updated_at=now,
    )
    payload = provider.create_payment(payment, attempt, channel)
    attempt.pay_payload = json.dumps(payload, ensure_ascii=False)
    db.add(attempt)
    db.flush()
    return attempt


def _notification_url(publication: AppPublication) -> tuple[str, dict]:
    snap = snapshot_of(publication)
    return publication.app_public_id, snap


def enqueue_payment_notification(
    db: Session, payment: Payment, publication: AppPublication, *, event_id: str
) -> NotificationJob | None:
    if not payment.notify_url:
        return None
    snap = snapshot_of(publication)
    now = now_utc()
    if payment.api_mode == "legacy":
        key = decrypt_secret(snap.get("legacy_key_enc"))
        url = legacy_callback_url(payment, publication, key)
        job = NotificationJob(
            event_id=event_id,
            event_type=SUCCESS_EVENT,
            mode="legacy",
            payment_id=payment.id,
            merchant_id=payment.merchant_id,
            app_id=payment.app_id,
            request_url=url,
            request_body="",
            status="pending",
            attempts=0,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
    else:
        body = {
            "id": event_id,
            "type": SUCCESS_EVENT,
            "version": "1",
            "created_at": iso_utc(now),
            "data": {
                "payment_id": payment.public_id,
                "merchant_order_no": payment.merchant_order_no,
                "status": "succeeded",
                "amount": payment.amount,
                "currency": payment.currency,
                "channel": payment.channel,
                "paid_at": iso_utc(payment.paid_at),
                "fee_amount": payment.fee_amount,
                "metadata": json.loads(payment.extra_data) if payment.extra_data else {},
            },
        }
        job = NotificationJob(
            event_id=event_id,
            event_type=SUCCESS_EVENT,
            mode="v2",
            payment_id=payment.id,
            merchant_id=payment.merchant_id,
            app_id=payment.app_id,
            request_url=payment.notify_url,
            request_body=json.dumps(body, ensure_ascii=False),
            status="pending",
            attempts=0,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
    db.add(job)
    return job


def confirm_payment(
    db: Session,
    payment: Payment,
    *,
    provider_transaction_id: str | None = None,
    amount: int | None = None,
    currency: str | None = None,
    attempt_public_id: str | None = None,
) -> Payment:
    db.refresh(payment)
    if payment.status == "succeeded":
        return payment
    if payment.status in {"failed", "canceled"}:
        raise conflict("该支付已关闭，不能再确认成功", "PAYMENT_STATE_CONFLICT")
    if amount is not None and amount != payment.amount:
        raise conflict("渠道金额与支付单不一致", "AMOUNT_MISMATCH")
    if currency is not None and currency != payment.currency:
        raise conflict("渠道币种与支付单不一致", "CURRENCY_MISMATCH")
    now = now_utc()
    fee = fee_for(payment.amount, payment.fee_bps)
    updated = db.execute(
        update(Payment)
        .where(
            Payment.id == payment.id,
            Payment.version == payment.version,
            Payment.status.in_(["pending", "requires_action", "processing", "closing", "expired"]),
        )
        .values(
            status="succeeded",
            paid_at=now,
            finalized_at=now,
            updated_at=now,
            fee_amount=fee,
            notify_acknowledged=not bool(payment.notify_url),
            version=payment.version + 1,
        )
        .execution_options(synchronize_session=False)
    )
    if updated.rowcount != 1:
        db.refresh(payment)
        if payment.status == "succeeded":
            return payment
        raise conflict("支付状态已经变化", "PAYMENT_STATE_CONFLICT")
    db.refresh(payment)
    attempt = None
    if attempt_public_id:
        attempt = db.scalar(
            select(PaymentAttempt).where(
                PaymentAttempt.payment_id == payment.id,
                PaymentAttempt.public_id == attempt_public_id,
            )
        )
    if attempt is None and payment.active_attempt_id:
        attempt = get_active_attempt(db, payment)
    if attempt is not None and attempt.status not in {"succeeded", "failed", "canceled"}:
        attempt.status = "succeeded"
        attempt.provider_order_id = provider_transaction_id
        attempt.completed_at = now
        attempt.updated_at = now
    publication = db.get(AppPublication, payment.app_id)
    if publication is None:
        raise conflict("应用配置不可用")
    job = enqueue_payment_notification(
        db, payment, publication, event_id=new_token("evt_", 12)
    )
    if job is None:
        payment.notify_acknowledged = True
    db.flush()
    return payment


def close_payment(db: Session, payment: Payment) -> Payment:
    db.refresh(payment)
    if payment.status == "succeeded":
        raise conflict("已收款的支付不能关闭", "PAYMENT_ALREADY_PAID")
    if payment.status in {"failed", "canceled", "expired"}:
        return payment
    now = now_utc()
    attempt = get_active_attempt(db, payment)
    if attempt is not None and attempt.status not in {"failed", "canceled", "succeeded"}:
        provider = get_provider(attempt.provider)
        if not provider.cancel_payment(payment, attempt):
            payment.status = "closing"
            payment.version += 1
            payment.updated_at = now
            db.flush()
            return payment
    updated = db.execute(
        update(Payment)
        .where(
            Payment.id == payment.id,
            Payment.version == payment.version,
            Payment.status.in_(["pending", "requires_action", "processing", "closing"]),
        )
        .values(
            status="canceled",
            active_attempt_id=None,
            finalized_at=now,
            updated_at=now,
            version=payment.version + 1,
        )
        .execution_options(synchronize_session=False)
    )
    if updated.rowcount != 1:
        db.refresh(payment)
        if payment.status == "succeeded":
            raise conflict("已收款的支付不能关闭", "PAYMENT_ALREADY_PAID")
        return payment
    if attempt is not None and attempt.status not in {"failed", "canceled", "succeeded"}:
        attempt.status = "canceled"
        attempt.completed_at = now
        attempt.updated_at = now
    db.refresh(payment)
    return payment


def expire_due_payments(db: Session, *, limit: int = 50) -> int:
    now = now_utc()
    rows = list(
        db.scalars(
            select(Payment)
            .where(Payment.expires_at <= now, Payment.status.in_(list(ACTIVE_PAYMENT_STATUSES)))
            .order_by(Payment.id)
            .limit(limit)
        )
    )
    count = 0
    for payment in rows:
        attempt = get_active_attempt(db, payment)
        if attempt is not None and attempt.status in {"requires_action", "processing"}:
            provider = get_provider(attempt.provider)
            if not provider.cancel_payment(payment, attempt):
                continue
        updated = db.execute(
            update(Payment)
            .where(
                Payment.id == payment.id,
                Payment.version == payment.version,
                Payment.status.in_(list(ACTIVE_PAYMENT_STATUSES)),
            )
            .values(
                status="expired",
                active_attempt_id=None,
                finalized_at=now,
                updated_at=now,
                version=payment.version + 1,
            )
            .execution_options(synchronize_session=False)
        )
        if updated.rowcount == 1:
            if attempt is not None and attempt.status in {"requires_action", "processing"}:
                attempt.status = "canceled"
                attempt.completed_at = now
                attempt.updated_at = now
            count += 1
    db.flush()
    return count


def _enqueue_refund_notification(
    db: Session, payment: Payment, refund: Refund, publication: AppPublication
) -> None:
    if payment.api_mode != "v2" or not payment.notify_url:
        return
    event_type = REFUND_SUCCESS_EVENT if refund.status == "succeeded" else REFUND_FAILED_EVENT
    event_id = new_token("evt_", 12)
    now = now_utc()
    data = {
        "refund_id": refund.public_id,
        "payment_id": payment.public_id,
        "merchant_refund_no": refund.merchant_refund_no,
        "status": refund.status,
        "amount": refund.amount,
        "currency": refund.currency,
        "completed_at": iso_utc(refund.completed_at),
    }
    if refund.failure_reason:
        data["failure_reason"] = refund.failure_reason
    body = {
        "id": event_id,
        "type": event_type,
        "version": "1",
        "created_at": iso_utc(now),
        "data": data,
    }
    db.add(
        NotificationJob(
            event_id=event_id,
            event_type=event_type,
            mode="v2",
            payment_id=payment.id,
            refund_id=refund.id,
            merchant_id=payment.merchant_id,
            app_id=payment.app_id,
            request_url=payment.notify_url,
            request_body=json.dumps(body, ensure_ascii=False),
            status="pending",
            attempts=0,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
    )


def get_refund(db: Session, refund_id: str) -> Refund:
    refund = db.scalar(select(Refund).where(Refund.public_id == refund_id))
    if refund is None:
        raise not_found("退款单不存在")
    return refund


def create_refund(
    db: Session,
    payment: Payment,
    *,
    amount: int,
    reason: str = "",
    merchant_refund_no: str | None = None,
) -> Refund:
    db.refresh(payment)
    if payment.status != "succeeded":
        raise conflict("只有已收款的支付才能退款", "PAYMENT_NOT_REFUNDABLE")
    if amount <= 0:
        raise bad_request("退款金额必须大于零")
    if merchant_refund_no:
        existing = db.scalar(
            select(Refund).where(
                Refund.app_id == payment.app_id,
                Refund.merchant_refund_no == merchant_refund_no,
            )
        )
        if existing:
            if existing.payment_id == payment.id and existing.amount == amount:
                return existing
            raise conflict("商户退款号已用于另一笔退款", "REFUND_NO_CONFLICT")
    now = now_utc()
    updated = db.execute(
        update(Payment)
        .where(
            Payment.id == payment.id,
            Payment.version == payment.version,
            Payment.status == "succeeded",
            Payment.amount - Payment.refunded_amount - Payment.refund_pending_amount >= amount,
        )
        .values(
            refund_pending_amount=Payment.refund_pending_amount + amount,
            version=payment.version + 1,
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if updated.rowcount != 1:
        db.refresh(payment)
        raise conflict("退款金额超过可退余额或支付状态已变化", "REFUND_EXCEEDS_AVAILABLE")
    db.refresh(payment)
    refund = Refund(
        public_id=new_token("ref_", 12),
        payment_id=payment.id,
        merchant_id=payment.merchant_id,
        app_id=payment.app_id,
        merchant_refund_no=merchant_refund_no,
        amount=amount,
        currency=payment.currency,
        status="processing",
        reason=(reason or "")[:300],
        created_at=now,
        updated_at=now,
    )
    db.add(refund)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("商户退款号已存在", "REFUND_NO_CONFLICT") from exc
    attempt = get_active_attempt(db, payment)
    provider = get_provider(attempt.provider if attempt else "test")
    ok, provider_refund_id, failure = provider.refund(payment, refund)
    complete_refund(
        db,
        refund,
        success=ok,
        provider_refund_id=provider_refund_id,
        failure_reason=failure,
    )
    return refund


def complete_refund(
    db: Session,
    refund: Refund,
    *,
    success: bool,
    provider_refund_id: str | None = None,
    failure_reason: str = "",
) -> Refund:
    db.refresh(refund)
    if refund.status != "processing":
        return refund
    now = now_utc()
    payment = db.get(Payment, refund.payment_id)
    if payment is None:
        raise not_found("支付单不存在")
    if success:
        payment.refund_pending_amount -= refund.amount
        payment.refunded_amount += refund.amount
        payment.updated_at = now
        payment.version += 1
        refund.status = "succeeded"
        refund.provider_refund_id = provider_refund_id
    else:
        payment.refund_pending_amount -= refund.amount
        payment.updated_at = now
        payment.version += 1
        refund.status = "failed"
        refund.failure_reason = (failure_reason or "渠道退款失败")[:300]
    refund.completed_at = now
    refund.updated_at = now
    publication = db.get(AppPublication, payment.app_id)
    if publication is not None:
        _enqueue_refund_notification(db, payment, refund, publication)
    db.flush()
    return refund
