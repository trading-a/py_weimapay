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

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import checkout_token, decrypt_secret, new_token
from app.core.errors import AppError, bad_request, conflict, not_found
from app.core.timeutil import iso_utc, now_utc
from app.models import (
    AppPublication,
    ManualCompletion,
    NotificationAttempt,
    NotificationJob,
    Payment,
    PaymentAttempt,
    Refund,
)
from app.services.notifications import deliver_notification_url
from app.services.providers import get_provider
from app.services.urls import validate_callback_url
from app.services.wallets import (
    credit_commission_refund,
    credit_online_recharge,
    debit_commission,
    wallet_balance,
)

ACTIVE_PAYMENT_STATUSES = {
    "pending",
    "requires_action",
    "processing",
    "closing",
}
PAYABLE_STATUSES = ACTIVE_PAYMENT_STATUSES | {"expired"}
SUPPLEMENTABLE_STATUSES = ACTIVE_PAYMENT_STATUSES | {"expired"}
SUCCESS_EVENT = "payment.succeeded"


def snapshot_of(publication: AppPublication) -> dict:
    return json.loads(publication.snapshot)


def get_publication_by_mid(db: Session, mid: str) -> AppPublication | None:
    return db.scalar(select(AppPublication).where(AppPublication.mid == str(mid)))


def get_publication_by_app_id(db: Session, app_public_id: str) -> AppPublication | None:
    return db.scalar(select(AppPublication).where(AppPublication.app_public_id == app_public_id))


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
    payable_amount: int | None = None,
    currency: str,
    description: str,
    channel: str | None = None,
    channel_type: int | None = None,
    qrcode_public_id: str | None = None,
    qrcode_name: str = "",
    qr_mode: str | None = None,
    active_amount_key: str | None = None,
    param: str = "",
    notify_url: str = "",
    return_url: str = "",
    extra_data: str = "",
    expires_in: int | None = None,
    business_type: str = "payment",
    beneficiary_merchant_id: int | None = None,
) -> Payment:
    merchant_order_no = (merchant_order_no or "").strip()
    if not merchant_order_no or len(merchant_order_no) > 128:
        raise bad_request("商户订单号不能为空且不能超过 128 个字符")
    if amount <= 0:
        raise bad_request("金额必须大于零")
    collected = amount if payable_amount is None else payable_amount
    if collected <= 0:
        raise bad_request("实付金额必须大于零")
    if currency != "CNY":
        raise bad_request("首版仅支持 CNY")
    if business_type not in {"payment", "recharge"}:
        raise bad_request("支付单类型不正确")
    if business_type == "recharge" and not beneficiary_merchant_id:
        raise bad_request("充值单缺少目标商户")
    snap = snapshot_of(publication)
    channels = snap.get("channels", [])
    if channel:
        allowed = [c for c in channels if c["code"] == channel]
        if not allowed:
            raise conflict("该支付方式不可用", "CHANNEL_UNAVAILABLE")
    elif channel_type is not None:
        if not any(int(c.get("channel_type") or 0) == channel_type for c in channels):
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
    commission_rate_bps = (
        int(snap.get("commission_rate_bps", 0)) if business_type == "payment" else 0
    )
    if business_type == "payment":
        expected_commission = fee_for(amount, commission_rate_bps)
        balance = wallet_balance(db, publication.merchant_id)
        if balance < 0 or (
            expected_commission > 0 and balance < expected_commission
        ):
            raise conflict("预付款余额不足，请先充值", "INSUFFICIENT_PREPAID_BALANCE")
    if business_type == "recharge":
        notify_url = ""
        return_url = ""
    else:
        domains = snap.get("allowed_domains", [])
        notify_url = validate_callback_url(notify_url or snap.get("default_notify_url", ""), domains)
        return_url = validate_callback_url(return_url or snap.get("default_return_url", ""), domains)
    if expires_in is None:
        expires_in = int(snap.get("timeout_minutes", 5)) * 60
    if expires_in < 60 or expires_in > 86400:
        raise bad_request("支付有效期必须在 60 到 86400 秒之间")
    now = now_utc()
    payment = Payment(
        public_id=new_token("pay_", 14),
        order_no=_order_no(db),
        merchant_id=publication.merchant_id,
        business_type=business_type,
        beneficiary_merchant_id=beneficiary_merchant_id if business_type == "recharge" else None,
        app_id=publication.app_id,
        app_public_id=publication.app_public_id,
        merchant_order_no=merchant_order_no,
        param=param[:500],
        description=description[:200],
        order_amount=amount,
        amount=collected,
        currency=currency,
        status="pending",
        channel=channel,
        channel_type=channel_type,
        qrcode_public_id=qrcode_public_id,
        qrcode_name=(qrcode_name or "")[:100],
        qr_mode=qr_mode,
        active_amount_key=active_amount_key,
        notify_url=notify_url,
        return_url=return_url,
        extra_data=extra_data,
        fee_bps=int(snap.get("fee_bps", 0)),
        commission_rate_bps=commission_rate_bps,
        commission_refunded_amount=0,
        version=0,
        expires_at=now + timedelta(seconds=expires_in),
        created_at=now,
        updated_at=now,
    )
    db.add(payment)
    try:
        db.flush()
    except IntegrityError as exc:
        if active_amount_key is not None:
            # 调用方在保存点内创建扫码支付，需要识别并重试金额占用冲突。
            raise
        db.rollback()
        raise conflict("商户订单号已存在", "ORDER_NO_EXISTS") from exc
    return payment


MAX_SCAN_AMOUNT = 1_000_000
MAX_SCAN_AMOUNT_ATTEMPTS = 1000


def has_personal_qr_channel(publication: AppPublication, channel_type: int) -> bool:
    for channel in snapshot_of(publication).get("channels", []):
        if (
            channel.get("provider") == "personal_qr"
            and channel.get("enabled", True)
            and int(channel.get("channel_type") or 0) == channel_type
        ):
            return True
    return False


def scan_qrcode_candidates(
    publication: AppPublication, channel_type: int
) -> tuple[list[dict], list[dict]]:
    snap = snapshot_of(publication)
    channels = {
        channel["code"]: channel
        for channel in snap.get("channels", [])
        if channel.get("provider") == "personal_qr"
        and channel.get("enabled", True)
        and int(channel.get("channel_type") or 0) == channel_type
    }
    any_codes: list[dict] = []
    fixed_codes: list[dict] = []
    for raw in snap.get("qrcodes", []):
        channel = channels.get(raw.get("channel"))
        content = str(raw.get("content") or "").strip()
        if channel is None or not content:
            continue
        item = {
            **raw,
            "content": content,
            "channel_type": channel.get("channel_type"),
        }
        if item.get("amount_mode") == "any":
            any_codes.append(item)
        elif item.get("amount_mode") == "fixed":
            fixed_codes.append(item)
    return any_codes, fixed_codes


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


def interface_state(payment: Payment) -> int:
    if payment.status == "succeeded":
        return 1 if payment.notify_acknowledged else 2
    if payment.status in {"failed", "canceled", "expired"}:
        return -1
    return 0


def payment_fields(payment: Payment, publication: AppPublication) -> dict:
    return {
        "payId": payment.merchant_order_no,
        "param": payment.param,
        "orderId": payment.order_no,
        "payType": payment.channel_type or 0,
        "price": amount_text(payment.order_amount),
        "reallyPrice": amount_text(payment.amount),
        "payUrl": pay_url(payment),
        "isAuto": 1 if payment.qr_mode == "any" else 0,
        "state": interface_state(payment),
        "timeOut": int(snapshot_of(publication).get("timeout_minutes", 5)),
        "date": int(calendar.timegm(payment.created_at.timetuple())),
    }


def sign_params(params: dict, key: str) -> str:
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


def callback_params(
    payment: Payment, publication: AppPublication, key: str
) -> dict[str, str]:
    price = amount_text(payment.order_amount)
    really_price = amount_text(payment.amount)
    params = {
        "mid": str(publication.mid or ""),
        "payId": payment.merchant_order_no,
        "param": payment.param,
        "type": str(payment.channel_type or ""),
        "price": price,
        "reallyPrice": really_price,
    }
    params["sign"] = sign_params(params, key)
    return params


def callback_url(
    payment: Payment, publication: AppPublication, key: str
) -> str:
    if not payment.notify_url:
        return ""
    return _append_query(payment.notify_url, callback_params(payment, publication, key))


def signed_return_url(
    payment: Payment, publication: AppPublication, key: str
) -> str:
    if not payment.return_url:
        return ""
    return _append_query(payment.return_url, callback_params(payment, publication, key))


def _beneficiary_name(payment: Payment) -> str:
    if payment.business_type != "recharge":
        return ""
    try:
        data = json.loads(payment.extra_data or "{}")
    except (TypeError, ValueError):
        return ""
    return str(data.get("beneficiary_merchant_name") or "")[:100]


def serialize_payment(payment: Payment) -> dict:
    return {
        "id": payment.id,
        "payment_id": payment.public_id,
        "order_no": payment.order_no,
        "merchant_order_no": payment.merchant_order_no,
        "description": payment.description,
        "order_amount": payment.order_amount,
        "amount": payment.amount,
        "currency": payment.currency,
        "status": payment.status,
        "channel": payment.channel,
        "channel_type": payment.channel_type,
        "qrcode_public_id": payment.qrcode_public_id,
        "qrcode_name": payment.qrcode_name,
        "qr_mode": payment.qr_mode,
        "fee_amount": payment.fee_amount,
        "commission_rate_bps": payment.commission_rate_bps,
        "commission_amount": payment.commission_amount,
        "commission_refunded_amount": payment.commission_refunded_amount,
        "business_type": payment.business_type,
        "beneficiary_merchant_id": payment.beneficiary_merchant_id,
        "beneficiary_merchant_name": _beneficiary_name(payment),
        "refunded_amount": payment.refunded_amount,
        "refund_pending_amount": payment.refund_pending_amount,
        "notify_acknowledged": payment.notify_acknowledged,
        "created_at": iso_utc(payment.created_at),
        "updated_at": iso_utc(payment.updated_at),
        "expires_at": iso_utc(payment.expires_at),
        "paid_at": iso_utc(payment.paid_at),
        "finalized_at": iso_utc(payment.finalized_at),
        "merchant_id": payment.merchant_id,
        "app_id": payment.app_public_id,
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
    channel_type: int | None = None,
) -> dict:
    channels = snapshot_of(publication).get("channels", [])
    if channel_code:
        for item in channels:
            if item["code"] == channel_code:
                return item
        raise conflict("该支付方式不可用", "CHANNEL_UNAVAILABLE")
    if channel_type is not None:
        for item in channels:
            if int(item.get("channel_type") or 0) == channel_type:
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
    channel_type: int | None = None,
    context: dict | None = None,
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
        payment.active_amount_key = None
        payment.version += 1
        db.flush()
        raise conflict("支付单已过期", "PAYMENT_EXPIRED")
    channel = select_channel(
        publication, channel_code=channel_code, channel_type=channel_type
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
    payload = provider.create_payment(payment, attempt, channel, context=context)
    attempt.pay_payload = json.dumps(payload, ensure_ascii=False)
    db.add(attempt)
    db.flush()
    return attempt


def _scan_payment_exists(
    db: Session, publication: AppPublication, merchant_order_no: str
) -> bool:
    return (
        db.scalar(
            select(Payment.id).where(
                Payment.app_id == publication.app_id,
                Payment.merchant_order_no == merchant_order_no,
            )
        )
        is not None
    )


def create_scan_payment(
    db: Session,
    publication: AppPublication,
    *,
    merchant_order_no: str,
    amount: int,
    currency: str,
    description: str,
    channel_type: int,
    param: str = "",
    notify_url: str = "",
    return_url: str = "",
    extra_data: str = "",
    expires_in: int | None = None,
    business_type: str = "payment",
    beneficiary_merchant_id: int | None = None,
) -> tuple[Payment, PaymentAttempt]:
    """按旧平台规则选个人收款码，分配唯一实付金额并立即创建支付尝试。"""
    any_codes, fixed_codes = scan_qrcode_candidates(publication, channel_type)
    if not any_codes and not fixed_codes:
        raise conflict("未配置可用收款二维码", "QRCODE_UNAVAILABLE")

    if any_codes:
        for offset in range(MAX_SCAN_AMOUNT_ATTEMPTS):
            payable = amount + offset
            if payable > MAX_SCAN_AMOUNT:
                break
            qrcode = secrets.choice(any_codes)
            try:
                with db.begin_nested():
                    payment = create_payment(
                        db,
                        publication,
                        merchant_order_no=merchant_order_no,
                        amount=amount,
                        payable_amount=payable,
                        currency=currency,
                        description=description,
                        channel=qrcode["channel"],
                        channel_type=channel_type,
                        qrcode_public_id=qrcode["public_id"],
                        qrcode_name=qrcode.get("name") or "",
                        qr_mode="any",
                        active_amount_key=f"{publication.app_id}:{channel_type}:{payable}",
                        param=param,
                        notify_url=notify_url,
                        return_url=return_url,
                        extra_data=extra_data,
                        expires_in=expires_in,
                        business_type=business_type,
                        beneficiary_merchant_id=beneficiary_merchant_id,
                    )
                    attempt = start_attempt(
                        db,
                        payment,
                        publication,
                        channel_code=qrcode["channel"],
                        context={"qrcode": qrcode},
                    )
                return payment, attempt
            except IntegrityError:
                if _scan_payment_exists(db, publication, merchant_order_no):
                    raise conflict("商户订单号已存在", "ORDER_NO_EXISTS")
                continue
        raise conflict("当前支付方式拥挤，请稍后重试", "AMOUNT_BUSY")

    matching = [item for item in fixed_codes if item.get("fixed_amount") == amount]
    if not matching:
        raise conflict("该订单金额没有对应的固定金额收款二维码", "QRCODE_UNAVAILABLE")
    qrcode = secrets.choice(matching)
    try:
        with db.begin_nested():
            payment = create_payment(
                db,
                publication,
                merchant_order_no=merchant_order_no,
                amount=amount,
                payable_amount=amount,
                currency=currency,
                description=description,
                channel=qrcode["channel"],
                channel_type=channel_type,
                qrcode_public_id=qrcode["public_id"],
                qrcode_name=qrcode.get("name") or "",
                qr_mode="fixed",
                active_amount_key=f"{publication.app_id}:{channel_type}:{amount}",
                param=param,
                notify_url=notify_url,
                return_url=return_url,
                extra_data=extra_data,
                expires_in=expires_in,
                business_type=business_type,
                beneficiary_merchant_id=beneficiary_merchant_id,
            )
            attempt = start_attempt(
                db,
                payment,
                publication,
                channel_code=qrcode["channel"],
                context={"qrcode": qrcode},
            )
        return payment, attempt
    except IntegrityError:
        if _scan_payment_exists(db, publication, merchant_order_no):
            raise conflict("商户订单号已存在", "ORDER_NO_EXISTS")
        raise conflict("该固定金额正在支付中，请稍后重试", "AMOUNT_BUSY")


def create_recharge_order(
    db: Session,
    publication: AppPublication,
    *,
    beneficiary_merchant_id: int,
    amount: int,
    beneficiary_merchant_name: str = "",
    channel_type: int | None = None,
    request_no: str = "",
) -> Payment:
    if publication.app_status != "active" or publication.merchant_status != "active":
        raise conflict("充值收款配置不可用", "RECHARGE_UNAVAILABLE")
    if beneficiary_merchant_id == publication.merchant_id:
        raise conflict("平台充值收款商户不能给自己充值", "RECHARGE_SELF_NOT_ALLOWED")
    if amount <= 0:
        raise bad_request("充值金额必须大于零")
    snap = snapshot_of(publication)
    channels = [
        c for c in snap.get("channels", []) if int(c.get("channel_type") or 0) in {1, 2, 4}
    ]
    if not channels:
        raise conflict("充值收款方式未配置", "RECHARGE_UNAVAILABLE")
    if channel_type is None:
        channel_type = int(channels[0]["channel_type"])
    if channel_type not in {1, 2, 4} or not any(
        int(c.get("channel_type") or 0) == channel_type for c in channels
    ):
        raise conflict("充值收款方式不可用", "RECHARGE_UNAVAILABLE")
    suffix = (request_no or "").strip()
    if (
        not suffix
        or len(suffix) > 80
        or any(
            ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
            for ch in suffix
        )
    ):
        suffix = new_token("", 14)
    merchant_order_no = f"rc_{beneficiary_merchant_id}_{suffix}"[:128]
    existing = db.scalar(
        select(Payment).where(
            Payment.app_id == publication.app_id,
            Payment.merchant_order_no == merchant_order_no,
        )
    )
    if existing is not None:
        if (
            existing.business_type == "recharge"
            and existing.beneficiary_merchant_id == beneficiary_merchant_id
            and existing.order_amount == amount
        ):
            return existing
        raise conflict("充值请求号已存在", "ORDER_NO_EXISTS")
    extra_data = json.dumps(
        {"beneficiary_merchant_name": (beneficiary_merchant_name or "")[:100]},
        ensure_ascii=False,
    )
    kwargs = {
        "merchant_order_no": merchant_order_no,
        "amount": amount,
        "currency": "CNY",
        "description": "账户充值",
        "channel_type": channel_type,
        "notify_url": "",
        "return_url": "",
        "extra_data": extra_data,
        "expires_in": int(snap.get("timeout_minutes", 5)) * 60,
        "business_type": "recharge",
        "beneficiary_merchant_id": beneficiary_merchant_id,
    }
    if has_personal_qr_channel(publication, channel_type):
        payment, _attempt = create_scan_payment(db, publication, **kwargs)
    else:
        payment = create_payment(db, publication, **kwargs)
        start_attempt(db, payment, publication, channel_type=channel_type)
    db.flush()
    return payment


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
    key = decrypt_secret(snap.get("key_enc"))
    url = callback_url(payment, publication, key)
    job = NotificationJob(
        event_id=event_id,
        event_type=SUCCESS_EVENT,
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
    is_recharge = payment.business_type == "recharge"
    commission = (
        0
        if is_recharge
        else fee_for(payment.order_amount, payment.commission_rate_bps)
    )
    updated = db.execute(
        update(Payment)
        .where(
            Payment.id == payment.id,
            Payment.version == payment.version,
            Payment.status.in_(["pending", "requires_action", "processing", "closing", "expired"]),
        )
        .values(
            status="succeeded",
            active_amount_key=None,
            paid_at=now,
            finalized_at=now,
            updated_at=now,
            fee_amount=fee,
            commission_amount=commission,
            notify_acknowledged=is_recharge or not bool(payment.notify_url),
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
    if is_recharge:
        credit_online_recharge(db, payment)
        db.flush()
        return payment
    debit_commission(db, payment, commission)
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


def _manual_completion_row(
    *,
    payment_id: int,
    payment_public_id: str,
    merchant_id: int,
    app_id: int,
    previous_status: str,
    outcome: str,
    reason: str,
    evidence_no: str,
    operator_user_id: int | None,
    operator_email: str,
    operator_display_name: str,
    notification_job_id: int | None,
    delivery: dict,
    error_message: str = "",
) -> ManualCompletion:
    return ManualCompletion(
        payment_id=payment_id,
        payment_public_id=payment_public_id,
        merchant_id=merchant_id,
        app_id=app_id,
        previous_status=previous_status,
        outcome=outcome,
        reason=(reason or "")[:300],
        evidence_no=(evidence_no or "")[:120],
        operator_user_id=operator_user_id,
        operator_email=(operator_email or "")[:255],
        operator_display_name=(operator_display_name or "")[:80],
        notification_job_id=notification_job_id,
        request_method=delivery.get("request_method", "GET"),
        request_url=str(delivery.get("request_url", ""))[:800],
        request_headers=json.dumps(delivery.get("request_headers", {}), ensure_ascii=False),
        request_body=delivery.get("request_body", ""),
        response_status=delivery.get("http_status"),
        response_headers=json.dumps(delivery.get("response_headers", {}), ensure_ascii=False),
        response_body=delivery.get("response_body", ""),
        response_body_truncated=bool(delivery.get("response_body_truncated")),
        duration_ms=int(delivery.get("duration_ms", 0) or 0),
        error_message=(error_message or "")[:500],
        created_at=delivery.get("finished_at") or now_utc(),
    )


def _record_synchronous_notification(
    db: Session,
    payment: Payment,
    url: str,
    delivery: dict,
    now: datetime,
) -> tuple[NotificationJob | None, bool]:
    """把商户同步确认的通知写入通知任务/投递记录，避免 worker 再次发送。"""
    job = db.scalar(
        select(NotificationJob)
        .where(NotificationJob.payment_id == payment.id)
        .order_by(NotificationJob.id.desc())
        .limit(1)
    )
    if job is not None and job.status == "delivered":
        return job, False
    if job is None:
        job = NotificationJob(
            event_id=new_token("evt_", 12),
            event_type=SUCCESS_EVENT,
            payment_id=payment.id,
            merchant_id=payment.merchant_id,
            app_id=payment.app_id,
            request_url=url,
            request_body="",
            status="delivered",
            attempts=1,
            next_attempt_at=now,
            lease_token=None,
            lease_until=None,
            last_http_status=delivery.get("http_status"),
            last_error="",
            last_attempt_at=now,
            delivered_at=now,
            created_at=now,
            updated_at=now,
        )
        db.add(job)
        db.flush()
    else:
        job.request_url = url
        job.status = "delivered"
        job.attempts = int(job.attempts or 0) + 1
        job.lease_token = None
        job.lease_until = None
        job.last_http_status = delivery.get("http_status")
        job.last_error = ""
        job.last_attempt_at = now
        job.delivered_at = now
        job.updated_at = now
        db.flush()
    next_no = int(
        db.scalar(
            select(func.max(NotificationAttempt.attempt_no)).where(
                NotificationAttempt.job_id == job.id
            )
        )
        or 0
    ) + 1
    db.add(
        NotificationAttempt(
            job_id=job.id,
            event_id=job.event_id,
            attempt_no=next_no,
            started_at=delivery.get("started_at") or now,
            finished_at=delivery.get("finished_at") or now,
            duration_ms=int(delivery.get("duration_ms", 0) or 0),
            request_method=delivery.get("request_method", "GET"),
            request_url=str(delivery.get("request_url", ""))[:800],
            request_headers=json.dumps(
                delivery.get("request_headers", {}), ensure_ascii=False
            ),
            request_body=delivery.get("request_body", ""),
            response_status=delivery.get("http_status"),
            response_headers=json.dumps(
                delivery.get("response_headers", {}), ensure_ascii=False
            ),
            response_body=delivery.get("response_body", ""),
            response_body_truncated=bool(delivery.get("response_body_truncated")),
            success=True,
            error_message="",
            created_at=delivery.get("finished_at") or now,
        )
    )
    db.flush()
    return job, True


def _supplement_recharge(
    db: Session,
    payment: Payment,
    *,
    reason: str,
    evidence_no: str,
    operator_user_id: int | None,
    operator_email: str,
    operator_display_name: str,
) -> tuple[Payment, int | None]:
    db.refresh(payment)
    payment_id = payment.id
    payment_public_id = payment.public_id
    merchant_id = payment.merchant_id
    app_id = payment.app_id
    previous_status = payment.status
    if payment.status == "succeeded":
        db.add(
            _manual_completion_row(
                payment_id=payment_id,
                payment_public_id=payment_public_id,
                merchant_id=merchant_id,
                app_id=app_id,
                previous_status=previous_status,
                outcome="already_succeeded",
                reason=reason,
                evidence_no=evidence_no,
                operator_user_id=operator_user_id,
                operator_email=operator_email,
                operator_display_name=operator_display_name,
                notification_job_id=None,
                delivery={"request_method": "MANUAL", "finished_at": now_utc()},
                error_message="订单已成功，无需补单",
            )
        )
        db.commit()
        raise conflict("订单已成功，无需补单", "PAYMENT_ALREADY_PAID")
    if payment.status not in SUPPLEMENTABLE_STATUSES:
        db.add(
            _manual_completion_row(
                payment_id=payment_id,
                payment_public_id=payment_public_id,
                merchant_id=merchant_id,
                app_id=app_id,
                previous_status=previous_status,
                outcome="state_conflict",
                reason=reason,
                evidence_no=evidence_no,
                operator_user_id=operator_user_id,
                operator_email=operator_email,
                operator_display_name=operator_display_name,
                notification_job_id=None,
                delivery={"request_method": "MANUAL", "finished_at": now_utc()},
                error_message=f"当前支付状态：{payment.status}",
            )
        )
        db.commit()
        raise conflict("当前支付状态不允许补单", "PAYMENT_STATE_CONFLICT")
    try:
        payment = confirm_payment(
            db,
            payment,
            provider_transaction_id=f"manual:{operator_user_id or 'unknown'}"[:120],
        )
        db.add(
            _manual_completion_row(
                payment_id=payment_id,
                payment_public_id=payment_public_id,
                merchant_id=merchant_id,
                app_id=app_id,
                previous_status=previous_status,
                outcome="succeeded",
                reason=reason,
                evidence_no=evidence_no,
                operator_user_id=operator_user_id,
                operator_email=operator_email,
                operator_display_name=operator_display_name,
                notification_job_id=None,
                delivery={"request_method": "MANUAL", "finished_at": now_utc()},
                error_message="",
            )
        )
        db.commit()
        db.refresh(payment)
        return payment, None
    except AppError as exc:
        db.rollback()
        db.add(
            _manual_completion_row(
                payment_id=payment_id,
                payment_public_id=payment_public_id,
                merchant_id=merchant_id,
                app_id=app_id,
                previous_status=previous_status,
                outcome="state_conflict",
                reason=reason,
                evidence_no=evidence_no,
                operator_user_id=operator_user_id,
                operator_email=operator_email,
                operator_display_name=operator_display_name,
                notification_job_id=None,
                delivery={"request_method": "MANUAL", "finished_at": now_utc()},
                error_message=str(exc)[:500],
            )
        )
        db.commit()
        raise


def supplement_payment(
    db: Session,
    payment: Payment,
    *,
    reason: str,
    evidence_no: str = "",
    operator_user_id: int | None = None,
    operator_email: str = "",
    operator_display_name: str = "",
) -> tuple[Payment, int | None]:
    """商户控制台补单：普通支付同步通知成功后确认，充值单直接确认并入账。"""
    db.refresh(payment)
    if payment.business_type == "recharge":
        return _supplement_recharge(
            db,
            payment,
            reason=reason,
            evidence_no=evidence_no,
            operator_user_id=operator_user_id,
            operator_email=operator_email,
            operator_display_name=operator_display_name,
        )
    if payment.status == "succeeded":
        raise conflict("订单已成功，无需补单", "PAYMENT_ALREADY_PAID")
    if payment.status not in SUPPLEMENTABLE_STATUSES:
        raise conflict("当前支付状态不允许补单", "PAYMENT_STATE_CONFLICT")
    if not payment.notify_url:
        raise conflict("订单未配置通知地址，无法补单", "NOTIFY_URL_MISSING")
    publication = db.get(AppPublication, payment.app_id)
    if publication is None:
        raise conflict("应用配置不可用", "PUBLICATION_UNAVAILABLE")
    key = decrypt_secret(snapshot_of(publication).get("key_enc"))
    url = callback_url(payment, publication, key)
    if not url:
        raise conflict("订单未配置通知地址，无法补单", "NOTIFY_URL_MISSING")

    payment_id = payment.id
    payment_public_id = payment.public_id
    merchant_id = payment.merchant_id
    app_id = payment.app_id
    previous_status = payment.status

    def completion_row(
        outcome: str,
        *,
        notification_job_id: int | None = None,
        error_message: str = "",
    ) -> ManualCompletion:
        return _manual_completion_row(
            payment_id=payment_id,
            payment_public_id=payment_public_id,
            merchant_id=merchant_id,
            app_id=app_id,
            previous_status=previous_status,
            outcome=outcome,
            reason=reason,
            evidence_no=evidence_no,
            operator_user_id=operator_user_id,
            operator_email=operator_email,
            operator_display_name=operator_display_name,
            notification_job_id=notification_job_id,
            delivery=delivery,
            error_message=error_message,
        )

    # 同步通知不能在数据库事务中执行；先结束只读查询事务。
    db.rollback()
    delivery = deliver_notification_url(url, connect_timeout=3.0, read_timeout=8.0)
    if not delivery.get("ok"):
        db.add(
            completion_row(
                "notification_failed",
                error_message=str(delivery.get("error", ""))[:500],
            )
        )
        db.commit()
        raise conflict("商户通知失败，支付状态未变更", "SUPPLEMENT_NOTIFICATION_FAILED")

    payment = db.get(Payment, payment_id)
    if payment is None:
        raise not_found("支付单不存在")
    now = now_utc()

    if payment.status == "succeeded":
        job, _ = _record_synchronous_notification(db, payment, url, delivery, now)
        if not payment.notify_acknowledged:
            payment.notify_acknowledged = True
            payment.version += 1
            payment.updated_at = now
        db.add(
            completion_row(
                "already_succeeded",
                notification_job_id=job.id if job else None,
                error_message="订单已由其他路径确认成功",
            )
        )
        db.commit()
        return payment, job.id if job else None

    if payment.status not in SUPPLEMENTABLE_STATUSES:
        db.add(
            completion_row(
                "state_conflict",
                error_message=f"当前支付状态：{payment.status}",
            )
        )
        db.commit()
        raise conflict("当前支付状态不允许补单", "PAYMENT_STATE_CONFLICT")

    try:
        payment = confirm_payment(
            db,
            payment,
            provider_transaction_id=f"manual:{operator_user_id or 'unknown'}"[:120],
        )
        job, recorded = _record_synchronous_notification(db, payment, url, delivery, now)
        if not payment.notify_acknowledged:
            payment.notify_acknowledged = True
            payment.version += 1
            payment.updated_at = now
        db.add(
            completion_row(
                "succeeded" if recorded else "already_succeeded",
                notification_job_id=job.id if job else None,
                error_message="" if recorded else "订单已由其他路径确认成功",
            )
        )
        db.commit()
        db.refresh(payment)
        return payment, job.id if job else None
    except AppError as exc:
        db.rollback()
        db.add(
            completion_row(
                "state_conflict",
                error_message=str(exc)[:500],
            )
        )
        db.commit()
        raise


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
            active_amount_key=None,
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
                active_amount_key=None,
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
    if payment.business_type == "recharge":
        raise conflict("充值单不支持系统退款", "RECHARGE_NOT_REFUNDABLE")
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
    if attempt is None:
        attempt = db.scalar(
            select(PaymentAttempt)
            .where(PaymentAttempt.payment_id == payment.id)
            .order_by(PaymentAttempt.id.desc())
            .limit(1)
        )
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


def _refund_commission_target(
    commission_amount: int, cumulative_refunded: int, paid_amount: int
) -> int:
    if commission_amount <= 0 or cumulative_refunded <= 0 or paid_amount <= 0:
        return 0
    target = (2 * commission_amount * cumulative_refunded + paid_amount) // (
        2 * paid_amount
    )
    return min(commission_amount, target)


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
        if payment.business_type != "recharge" and payment.commission_amount:
            target_refund = _refund_commission_target(
                int(payment.commission_amount),
                payment.refunded_amount,
                payment.amount,
            )
            delta = target_refund - int(payment.commission_refunded_amount or 0)
            if delta > 0:
                credit_commission_refund(
                    db,
                    payment,
                    refund_public_id=refund.public_id,
                    amount=delta,
                )
                payment.commission_refunded_amount = target_refund
    else:
        payment.refund_pending_amount -= refund.amount
        payment.updated_at = now
        payment.version += 1
        refund.status = "failed"
        refund.failure_reason = (failure_reason or "渠道退款失败")[:300]
    refund.completed_at = now
    refund.updated_at = now
    db.flush()
    return refund
