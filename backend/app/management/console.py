from __future__ import annotations

import json
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.crypto import decrypt_secret
from app.core.db import get_db
from app.core.errors import AppError, bad_request, conflict, forbidden, not_found
from app.core.timeutil import iso_utc, local_day_start_utc, now_utc
from app.management.deps import (
    csrf_auth,
    get_auth,
    require_active_merchant,
    require_platform,
    require_scope_permission,
)
from app.models import (
    AppPublication,
    AppPushLog,
    AuditLog,
    BrowserSession,
    ChannelAccount,
    ManualCompletion,
    Merchant,
    MerchantApp,
    NotificationAttempt,
    NotificationJob,
    Payment,
    PaymentAttempt,
    Refund,
    WalletLedger,
)
from app.services.app_scope import resolve_app_filter, resolve_app_scope
from app.services.auth import AuthContext, add_audit
from app.services.control import (
    create_app,
    create_merchant,
    ensure_first_app,
    get_merchant,
    publish_app,
    republish_all,
    republish_merchant,
    rotate_secret,
    serialize_app,
    serialize_merchant,
    update_app,
    update_merchant_profile,
)
from app.services.internal_client import gateway_request
from app.services.monitor_config import build_monitor_config
from app.services.notifications import redact_notification_url
from app.services.payments import (
    ACTIVE_PAYMENT_STATUSES,
    SUPPLEMENTABLE_STATUSES,
    pay_url,
    serialize_attempt,
    serialize_payment,
    serialize_refund,
)
from app.services.recharge import (
    availability as recharge_availability,
    get_settings as get_recharge_settings,
    serialize_settings as serialize_recharge_settings,
    validate_amount as validate_recharge_amount,
)
from app.services.reports import overview, statistics as build_statistics
from app.services.system_configs import require_app_creation, require_merchant_registration
from app.services.wallets import grant_initial_gift, serialize_ledger, wallet_balance

router = APIRouter(prefix="/api/console")

PAYMENT_STATUSES = {
    "pending",
    "requires_action",
    "processing",
    "closing",
    "succeeded",
    "failed",
    "canceled",
    "expired",
}


def _payment_scope(query, ctx: AuthContext):  # noqa: ANN001
    if ctx.is_platform:
        return query
    return query.where(Payment.merchant_id == ctx.merchant_id)


def _enrich_payment(db: Session, payment: Payment) -> dict:
    data = serialize_payment(payment)
    merchant = db.get(Merchant, payment.merchant_id)
    app = db.get(MerchantApp, payment.app_id)
    data["merchant_name"] = merchant.name if merchant else "未知商户"
    data["app_name"] = app.name if app else payment.app_public_id
    data["app_public_id"] = payment.app_public_id
    return data


def _enrich_refund(db: Session, refund: Refund, payment: Payment | None = None) -> dict:
    data = serialize_refund(refund)
    payment = payment or db.get(Payment, refund.payment_id)
    data["payment_public_id"] = payment.public_id if payment else None
    data["order_no"] = payment.order_no if payment else None
    data["merchant_order_no"] = payment.merchant_order_no if payment else None
    data["merchant_id"] = refund.merchant_id
    merchant = db.get(Merchant, refund.merchant_id)
    app = db.get(MerchantApp, refund.app_id)
    data["merchant_name"] = merchant.name if merchant else "未知商户"
    data["app_public_id"] = app.public_id if app else None
    data["app_name"] = app.name if app else "未知应用"
    return data


def _manual_completion_view(row: ManualCompletion) -> dict:
    return {
        "id": row.id,
        "created_at": iso_utc(row.created_at),
        "operator_user_id": row.operator_user_id,
        "operator_email": row.operator_email,
        "operator_display_name": row.operator_display_name,
        "previous_status": row.previous_status,
        "outcome": row.outcome,
        "reason": row.reason,
        "evidence_no": row.evidence_no,
        "notification_job_id": row.notification_job_id,
        "http_status": row.response_status,
        "error_message": row.error_message,
    }


def _job_view(
    job: NotificationJob,
    payment: Payment | None = None,
    app: MerchantApp | None = None,
) -> dict:
    return {
        "id": job.id,
        "event_id": job.event_id,
        "event_type": job.event_type,
        "app_public_id": app.public_id if app else None,
        "app_name": app.name if app else "未知应用",
        "payment_id": job.payment_id,
        "payment_public_id": payment.public_id if payment else None,
        "merchant_order_no": payment.merchant_order_no if payment else None,
        "url": job.request_url.split("?")[0],
        "status": job.status,
        "attempts": job.attempts,
        "last_http_status": job.last_http_status,
        "last_error": job.last_error,
        "next_attempt_at": iso_utc(job.next_attempt_at),
        "last_attempt_at": iso_utc(job.last_attempt_at),
        "delivered_at": iso_utc(job.delivered_at),
        "created_at": iso_utc(job.created_at),
    }


def _json_dict(value: str) -> dict:
    try:
        parsed = json.loads(value or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _merchant_app_push_view(log: AppPushLog, db: Session, merchant_id: int) -> dict:
    payment = db.get(Payment, log.payment_id) if log.payment_id else None
    if payment is not None and payment.merchant_id != merchant_id:
        payment = None
    app = db.get(MerchantApp, log.app_id) if log.app_id else None
    if app is not None and app.merchant_id != merchant_id:
        app = None
    job = db.get(NotificationJob, log.notification_job_id) if log.notification_job_id else None
    if job is not None and job.merchant_id != merchant_id:
        job = None
    return {
        "id": log.id,
        "created_at": iso_utc(log.created_at),
        "mid": log.mid,
        "channel_type": log.channel_type,
        "price_text": log.price_text,
        "timestamp_text": log.timestamp_text,
        "outcome": log.outcome,
        "success": log.success,
        "response_code": log.response_code,
        "message": log.message,
        "request_method": log.request_method,
        "request_url": log.request_url,
        "client_ip": log.client_ip,
        "duration_ms": log.duration_ms,
        "app_id": log.app_id,
        "app_public_id": app.public_id if app else None,
        "app_name": app.name if app else ("未识别应用" if log.app_id is None else "未知应用"),
        "payment_id": log.payment_id,
        "payment_public_id": payment.public_id if payment else None,
        "order_no": payment.order_no if payment else None,
        "merchant_order_no": payment.merchant_order_no if payment else None,
        "notification_job_id": log.notification_job_id if job else None,
        "notification_status": job.status if job else None,
        "notification_attempts": job.attempts if job else 0,
        "notification_last_http_status": job.last_http_status if job else None,
        "notification_last_error": job.last_error if job else "",
        "notification_delivered_at": iso_utc(job.delivered_at) if job else None,
    }


@router.get("/summary")
def summary(
    app_public_id: str | None = None,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    if ctx.is_platform:
        require_platform(ctx, "platform:dashboard:read")
        app = resolve_app_scope(db, app_public_id)
        data = overview(db, None, 14, app_id=app.id if app else None)
        data["recent_payments"] = [_enrich_payment(db, p) for p in data["recent_payments"]]
        merchant_counts = {
            status: count
            for status, count in db.execute(
                select(Merchant.status, func.count(Merchant.id)).group_by(Merchant.status)
            ).all()
        }
        data["scope"] = {"type": "platform"}
        data["merchants"] = {
            "total": sum(merchant_counts.values()),
            "pending": merchant_counts.get("pending", 0),
            "active": merchant_counts.get("active", 0),
            "suspended": merchant_counts.get("suspended", 0),
        }
        data["pending_merchants"] = [
            serialize_merchant(item)
            for item in db.scalars(
                select(Merchant).where(Merchant.status == "pending").order_by(Merchant.id.desc()).limit(5)
            )
        ]
        return data
    if ctx.merchant_id is not None:
        require_active_merchant(ctx)
        app = resolve_app_scope(db, app_public_id, merchant_id=ctx.merchant_id)
        data = overview(db, ctx.merchant_id, 14, app_id=app.id if app else None)
        data["recent_payments"] = [_enrich_payment(db, p) for p in data["recent_payments"]]
        data["scope"] = {"type": "merchant", "merchant_id": ctx.merchant_id}
        data["merchant"] = serialize_merchant(ctx.merchant)
        return data
    return {"scope": {"type": "patron"}, "needs_merchant": True}


@router.get("/stats")
def stats(
    days: int = Query(14, ge=1, le=90),
    app_public_id: str | None = None,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    if ctx.is_platform:
        require_platform(ctx, "platform:dashboard:read")
        merchant_id = None
        app = resolve_app_scope(db, app_public_id)
    else:
        merchant_id = require_active_merchant(ctx)
        app = resolve_app_scope(db, app_public_id, merchant_id=merchant_id)
    data = overview(db, merchant_id, days, app_id=app.id if app else None)
    data["recent_payments"] = [_enrich_payment(db, p) for p in data["recent_payments"]]
    return data


@router.get("/statistics")
def statistics_view(
    days: int = Query(30, ge=1, le=90),
    channel: str | None = None,
    merchant_id: int | None = None,
    app_public_id: str | None = None,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    if ctx.is_platform:
        require_platform(ctx, "platform:dashboard:read")
        target_merchant_id = merchant_id
        if target_merchant_id is not None and db.get(Merchant, target_merchant_id) is None:
            raise not_found("商户不存在")
    else:
        target_merchant_id = require_active_merchant(ctx)
    app = resolve_app_scope(db, app_public_id, merchant_id=target_merchant_id)
    return build_statistics(
        db,
        target_merchant_id,
        days=days,
        channel=channel or None,
        app_id=app.id if app else None,
    )


@router.get("/merchants")
def list_merchants(
    status: str | None = None,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    if ctx.is_platform:
        require_platform(ctx, "platform:merchants:read")
        stmt = select(Merchant).order_by(Merchant.id.desc())
        if status:
            stmt = stmt.where(Merchant.status == status)
        return {"items": [serialize_merchant(m) for m in db.scalars(stmt)]}
    if ctx.merchant_id and ctx.merchant:
        rows = db.scalars(
            select(Merchant)
            .where(Merchant.owner_user_id == ctx.user.id)
            .order_by(Merchant.id)
        )
        return {"items": [serialize_merchant(m) for m in rows]}
    return {"items": []}


@router.post("/merchants")
def new_merchant(
    payload: dict,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    if ctx.user.platform_role:
        raise forbidden("平台管理员账号仅用于平台管理入口，商户工作台请使用独立的商户账号")
    require_merchant_registration(db)
    merchant = create_merchant(
        db,
        name=payload.get("name") or "",
        owner_user_id=ctx.user.id,
        contact_name=str(payload.get("contact_name") or ctx.user.display_name),
        contact_email=str(payload.get("contact_email") or ctx.user.email),
        contact_phone=str(payload.get("contact_phone") or ""),
        remark=str(payload.get("remark") or ""),
    )
    session = db.get(BrowserSession, ctx.session.id)
    if session:
        session.active_scope_type = "merchant"
        session.active_merchant_id = merchant.id
    add_audit(
        db,
        action="merchant.create",
        actor_user_id=ctx.user.id,
        merchant_id=merchant.id,
        target_type="merchant",
        target_id=merchant.public_id,
    )
    db.commit()
    return {"merchant": serialize_merchant(merchant)}


@router.patch("/merchants/{merchant_id}")
def edit_merchant(
    merchant_id: int,
    payload: dict,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    require_active_merchant(ctx)
    if merchant_id != ctx.merchant_id:
        raise not_found("商户不存在")
    merchant = get_merchant(db, merchant_id)
    update_merchant_profile(db, merchant, payload)
    add_audit(
        db,
        action="merchant.update",
        actor_user_id=ctx.user.id,
        merchant_id=merchant.id,
        target_type="merchant",
        target_id=merchant.public_id,
    )
    db.commit()
    return {"merchant": serialize_merchant(merchant)}


@router.post("/merchants/{merchant_id}/approve")
def approve_merchant(
    merchant_id: int,
    payload: dict,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    require_platform(ctx, "platform:merchants:review")
    merchant = db.scalar(
        select(Merchant).where(Merchant.id == merchant_id).with_for_update()
    )
    if merchant is None:
        raise not_found("商户不存在")
    actor_type = "platform_admin" if ctx.is_platform else "merchant_user"
    if merchant.status != "active":
        merchant.status = "active"
        merchant.approved_at = now_utc()
        merchant.review_reason = str(payload.get("reason") or "审核通过")[:500]
        republish_merchant(db, merchant.id)
        grant_initial_gift(db, merchant)
        add_audit(
            db,
            action="merchant.approve",
            actor_user_id=ctx.user.id,
            actor_type=actor_type,
            merchant_id=merchant.id,
            target_type="merchant",
            target_id=merchant.public_id,
            detail=merchant.review_reason,
        )
    app, created = ensure_first_app(db, merchant.id)
    if created and app is not None:
        add_audit(
            db,
            action="app.create",
            actor_user_id=ctx.user.id,
            actor_type=actor_type,
            merchant_id=merchant.id,
            app_id=app.id,
            target_type="app",
            target_id=app.public_id,
            detail="商户审批通过，自动创建默认收款应用",
        )
    db.commit()
    return {
        "merchant": serialize_merchant(merchant),
        "default_app_created": created,
    }


@router.post("/merchants/{merchant_id}/suspend")
def suspend_merchant(
    merchant_id: int,
    payload: dict,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    require_platform(ctx, "platform:merchants:review")
    merchant = get_merchant(db, merchant_id)
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise bad_request("请填写暂停原因")
    merchant.status = "suspended"
    merchant.review_reason = reason[:500]
    republish_merchant(db, merchant.id)
    add_audit(
        db,
        action="merchant.suspend",
        actor_user_id=ctx.user.id,
        merchant_id=merchant.id,
        target_type="merchant",
        target_id=merchant.public_id,
        detail=reason,
    )
    db.commit()
    return {"merchant": serialize_merchant(merchant)}


@router.get("/apps")
def apps(
    merchant_id: int | None = None,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    if ctx.is_platform:
        require_platform(ctx, "platform:apps:read")
        stmt = select(MerchantApp).order_by(MerchantApp.id.desc())
        if merchant_id:
            stmt = stmt.where(MerchantApp.merchant_id == merchant_id)
    elif ctx.merchant_id is not None:
        require_active_merchant(ctx)
        stmt = (
            select(MerchantApp)
            .where(MerchantApp.merchant_id == ctx.merchant_id)
            .order_by(MerchantApp.id)
        )
    else:
        raise forbidden()
    items = [serialize_app(db, app) for app in db.scalars(stmt)]
    return {"items": items}


@router.get("/app-options")
def app_options(
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    """Lightweight picker data for app scope selectors."""
    merchant_id = require_active_merchant(ctx)
    rows = db.scalars(
        select(MerchantApp)
        .where(MerchantApp.merchant_id == merchant_id)
        .order_by(MerchantApp.id)
    )
    return {
        "items": [
            {"public_id": app.public_id, "name": app.name, "status": app.status}
            for app in rows
        ]
    }


@router.post("/apps")
def new_app(
    payload: dict,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    merchant_id = require_active_merchant(ctx)
    require_app_creation(db)
    app, secrets = create_app(db, merchant_id, payload)
    add_audit(
        db,
        action="app.create",
        actor_user_id=ctx.user.id,
        merchant_id=merchant_id,
        app_id=app.id,
        target_type="app",
        target_id=app.public_id,
        detail=app.name,
    )
    db.commit()
    return {"app": serialize_app(db, app), "secrets": secrets}


def _merchant_app(db: Session, ctx: AuthContext, app_id: int) -> MerchantApp:
    merchant_id = require_active_merchant(ctx)
    app = db.get(MerchantApp, app_id)
    if app is None or app.merchant_id != merchant_id:
        raise not_found("应用不存在")
    return app


@router.patch("/apps/{app_id}")
def edit_app(
    app_id: int,
    payload: dict,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    app = _merchant_app(db, ctx, app_id)
    app, secrets = update_app(db, app, payload)
    add_audit(
        db,
        action="app.update",
        actor_user_id=ctx.user.id,
        merchant_id=app.merchant_id,
        app_id=app.id,
        target_type="app",
        target_id=app.public_id,
        detail=app.name,
    )
    db.commit()
    return {"app": serialize_app(db, app), "secrets": secrets}


@router.get("/apps/{app_id}/monitor-config")
def app_monitor_config(
    app_id: int,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    app = _merchant_app(db, ctx, app_id)
    config = build_monitor_config(app)
    add_audit(
        db,
        action="app.monitor_config.view",
        actor_user_id=ctx.user.id,
        merchant_id=app.merchant_id,
        app_id=app.id,
        target_type="app",
        target_id=app.public_id,
        detail=app.name,
    )
    db.commit()
    return {
        "app_id": app.id,
        "app_name": app.name,
        "mid": app.mid,
        "gateway_host": config.gateway_host,
        "config_string": config.config_string,
        "qr_data_url": config.qr_data_url,
    }


@router.get("/apps/{app_id}/credentials")
def app_credentials(
    app_id: int,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    app = _merchant_app(db, ctx, app_id)
    key = decrypt_secret(app.key_enc) if app.key_enc else ""
    add_audit(
        db,
        action="app.credentials.view",
        actor_user_id=ctx.user.id,
        merchant_id=app.merchant_id,
        app_id=app.id,
        target_type="app",
        target_id=app.public_id,
        detail=app.name,
    )
    db.commit()
    return {
        "app": serialize_app(db, app),
        "mid": app.mid or "",
        "key": key,
    }


@router.post("/apps/{app_id}/rotate-secret")
def rotate_app_secret(
    app_id: int,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    app = _merchant_app(db, ctx, app_id)
    secret = rotate_secret(db, app)
    add_audit(
        db,
        action="app.rotate_secret",
        actor_user_id=ctx.user.id,
        merchant_id=app.merchant_id,
        app_id=app.id,
        target_type="app",
        target_id=app.public_id,
    )
    db.commit()
    return {"app": serialize_app(db, app), "key": secret}


def _serialize_channel(channel: ChannelAccount) -> dict:
    return {
        "id": channel.id,
        "code": channel.code,
        "display_name": channel.display_name,
        "channel_type": channel.channel_type,
        "provider": channel.provider,
        "enabled": channel.enabled,
        "fee_bps": channel.fee_bps,
        "test_provider": channel.provider == "test",
    }


@router.get("/channels")
def channels(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    if ctx.is_platform:
        require_platform(ctx, "platform:channels:read")
        rows = list(db.scalars(select(ChannelAccount).order_by(ChannelAccount.sort_order, ChannelAccount.id)))
    elif ctx.merchant_id:
        rows = list(
            db.scalars(
                select(ChannelAccount)
                .where(ChannelAccount.enabled.is_(True))
                .order_by(ChannelAccount.sort_order, ChannelAccount.id)
            )
        )
    else:
        rows = []
    return {"items": [_serialize_channel(c) for c in rows]}


@router.patch("/channels/{channel_id}")
def edit_channel(
    channel_id: int,
    payload: dict,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    require_platform(ctx, "platform:channels:manage")
    channel = db.get(ChannelAccount, channel_id)
    if channel is None:
        raise not_found("渠道不存在")
    if "display_name" in payload:
        name = str(payload.get("display_name") or "").strip()
        if not name or len(name) > 60:
            raise bad_request("渠道名称不正确")
        channel.display_name = name
    if "enabled" in payload:
        channel.enabled = bool(payload.get("enabled"))
    republish_all(db)
    add_audit(
        db,
        action="channel.update",
        actor_user_id=ctx.user.id,
        target_type="channel",
        target_id=channel.code,
        detail=f"enabled={channel.enabled}",
    )
    db.commit()
    return {"channel": _serialize_channel(channel)}


def _payment_filters(
    stmt,
    ctx: AuthContext,
    status: str | None,
    q: str | None,
    channel: str | None,
    app_id: int | None = None,
    qrcode_public_id: str | None = None,
):
    stmt = _payment_scope(stmt, ctx)
    if app_id is not None:
        stmt = stmt.where(Payment.app_id == app_id)
    if status:
        if status not in PAYMENT_STATUSES:
            raise bad_request("支付状态不正确")
        stmt = stmt.where(Payment.status == status)
    if channel:
        stmt = stmt.where(Payment.channel == channel)
    if qrcode_public_id:
        stmt = stmt.where(Payment.qrcode_public_id == qrcode_public_id.strip())
    if q:
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Payment.order_no.like(term),
                Payment.public_id.like(term),
                Payment.merchant_order_no.like(term),
            )
        )
    return stmt


@router.get("/payments")
def payments(
    status: str | None = None,
    q: str | None = None,
    channel: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    app_public_id: str | None = None,
    qrcode_public_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    require_scope_permission(ctx, platform="platform:payments:read")
    app = resolve_app_scope(
        db,
        app_public_id,
        merchant_id=None if ctx.is_platform else ctx.merchant_id,
    )
    base = select(Payment)
    base = _payment_filters(
        base, ctx, status, q, channel, app.id if app else None, qrcode_public_id
    )
    if date_from:
        try:
            base = base.where(Payment.created_at >= local_day_start_utc(date_from))
        except ValueError as exc:
            raise bad_request("开始日期格式不正确") from exc
    if date_to:
        try:
            base = base.where(
                Payment.created_at < local_day_start_utc(date_to) + timedelta(days=1)
            )
        except ValueError as exc:
            raise bad_request("结束日期格式不正确") from exc
    count_stmt = select(func.count()).select_from(base.subquery())
    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            base.order_by(Payment.created_at.desc(), Payment.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "items": [_enrich_payment(db, p) for p in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def _scoped_payment(db: Session, ctx: AuthContext, payment_id: int) -> Payment:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise not_found("支付单不存在")
    if not ctx.is_platform and payment.merchant_id != ctx.merchant_id:
        raise not_found("支付单不存在")
    return payment


@router.get("/payments/{payment_id}")
def payment_detail(
    payment_id: int,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    require_scope_permission(ctx, platform="platform:payments:read")
    payment = _scoped_payment(db, ctx, payment_id)
    attempts = list(
        db.scalars(
            select(PaymentAttempt)
            .where(PaymentAttempt.payment_id == payment.id)
            .order_by(PaymentAttempt.id.desc())
        )
    )
    refunds = list(
        db.scalars(select(Refund).where(Refund.payment_id == payment.id).order_by(Refund.id.desc()))
    )
    jobs = list(
        db.scalars(
            select(NotificationJob)
            .where(NotificationJob.payment_id == payment.id)
            .order_by(NotificationJob.id.desc())
        )
    )
    completions = list(
        db.scalars(
            select(ManualCompletion)
            .where(ManualCompletion.payment_id == payment.id)
            .order_by(ManualCompletion.id.desc())
        )
    )
    app_ids = {job.app_id for job in jobs}
    job_apps = (
        {
            app.id: app
            for app in db.scalars(select(MerchantApp).where(MerchantApp.id.in_(app_ids)))
        }
        if app_ids
        else {}
    )
    data = _enrich_payment(db, payment)
    data["attempts"] = [serialize_attempt(a) for a in attempts]
    data["refunds"] = [_enrich_refund(db, r, payment) for r in refunds]
    data["notifications"] = [
        _job_view(j, payment, job_apps.get(j.app_id)) for j in jobs
    ]
    data["manual_completions"] = [_manual_completion_view(row) for row in completions]
    is_recharge = payment.business_type == "recharge"
    data["can_refund"] = (
        not is_recharge
        and payment.status == "succeeded"
        and ("platform:refunds:create" in ctx.permissions if ctx.is_platform else True)
    )
    data["can_supplement"] = (
        ctx.merchant_id is not None
        and payment.merchant_id == ctx.merchant_id
        and payment.status in SUPPLEMENTABLE_STATUSES
        and (is_recharge or bool(payment.notify_url))
    )
    return {"payment": data}


@router.get("/refunds")
def refunds(
    status: str | None = None,
    app_public_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    require_scope_permission(ctx, platform="platform:refunds:read")
    app = resolve_app_scope(
        db,
        app_public_id,
        merchant_id=None if ctx.is_platform else ctx.merchant_id,
    )
    stmt = select(Refund).join(Payment, Payment.id == Refund.payment_id)
    if not ctx.is_platform:
        stmt = stmt.where(Payment.merchant_id == ctx.merchant_id)
    if app is not None:
        stmt = stmt.where(Refund.app_id == app.id)
    if status:
        stmt = stmt.where(Refund.status == status)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(Refund.created_at.desc(), Refund.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "items": [_enrich_refund(db, r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/payments/{payment_id}/refunds")
def refund_payment(
    payment_id: int,
    payload: dict,
    request: Request,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    require_scope_permission(ctx, platform="platform:refunds:create")
    payment = _scoped_payment(db, ctx, payment_id)
    amount = payload.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise bad_request("退款金额必须是大于零的整数分")
    result = gateway_request(
        "POST",
        f"/internal/v1/payments/{payment.public_id}/refunds",
        {"amount": amount, "reason": str(payload.get("reason") or "")[:300]},
    )
    add_audit(
        db,
        action="payment.refund",
        actor_user_id=ctx.user.id,
        merchant_id=payment.merchant_id,
        app_id=payment.app_id,
        target_type="payment",
        target_id=payment.public_id,
        detail=f"amount={amount}",
        request=request,
    )
    db.commit()
    data = result.get("data") or {}
    data["payment_id"] = payment.public_id
    return {"refund": data}


@router.post("/payments/{payment_id}/supplement")
def supplement_payment_route(
    payment_id: int,
    payload: dict,
    request: Request,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    require_active_merchant(ctx)
    payment = _scoped_payment(db, ctx, payment_id)
    raw_reason = payload.get("reason")
    reason = raw_reason.strip() if isinstance(raw_reason, str) else ""
    if not reason or len(reason) > 300:
        raise bad_request("补单原因不能为空且不能超过 300 个字符")
    raw_evidence = payload.get("evidence_no")
    if raw_evidence is not None and not isinstance(raw_evidence, str):
        raise bad_request("凭证号格式不正确")
    evidence_no = (raw_evidence or "").strip()
    if len(evidence_no) > 120:
        raise bad_request("凭证号不能超过 120 个字符")
    payment_public_id = payment.public_id
    merchant_id = payment.merchant_id
    app_id = payment.app_id
    amount = payment.amount
    previous_status = payment.status
    result = gateway_request(
        "POST",
        f"/internal/v1/payments/{payment_public_id}/supplement",
        {
            "reason": reason,
            "evidence_no": evidence_no,
            "operator_user_id": ctx.user.id,
            "operator_email": ctx.user.email,
            "operator_display_name": ctx.user.display_name,
        },
        timeout=15,
    )
    add_audit(
        db,
        action="payment.supplement",
        actor_user_id=ctx.user.id,
        merchant_id=merchant_id,
        app_id=app_id,
        target_type="payment",
        target_id=payment_public_id,
        detail=(
            f"previous_status={previous_status};amount={amount};reason={reason};"
            f"evidence_no={evidence_no};operator={ctx.user.email}"
        ),
        request=request,
    )
    db.commit()
    data = result.get("data") or {}
    return {
        "payment": data.get("payment"),
        "notification_job_id": data.get("notification_job_id"),
    }


@router.get("/notifications")
def notifications(
    status: str | None = None,
    app_public_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    require_scope_permission(ctx, platform="platform:notifications:read")
    app = resolve_app_scope(
        db,
        app_public_id,
        merchant_id=None if ctx.is_platform else ctx.merchant_id,
    )
    stmt = select(NotificationJob)
    if not ctx.is_platform:
        stmt = stmt.where(NotificationJob.merchant_id == ctx.merchant_id)
    if app is not None:
        stmt = stmt.where(NotificationJob.app_id == app.id)
    if status:
        stmt = stmt.where(NotificationJob.status == status)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(NotificationJob.created_at.desc(), NotificationJob.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    app_ids = {job.app_id for job in rows}
    apps = (
        {
            item.id: item
            for item in db.scalars(select(MerchantApp).where(MerchantApp.id.in_(app_ids)))
        }
        if app_ids
        else {}
    )
    items = []
    for job in rows:
        items.append(
            _job_view(
                job,
                db.get(Payment, job.payment_id),
                apps.get(job.app_id),
            )
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/notifications/{job_id}/resend")
def resend(
    job_id: int,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    require_scope_permission(ctx, platform="platform:notifications:resend")
    job = db.get(NotificationJob, job_id)
    if job is None or (not ctx.is_platform and job.merchant_id != ctx.merchant_id):
        raise not_found("通知任务不存在")
    result = gateway_request("POST", f"/internal/v1/notifications/{job.id}/resend")
    add_audit(
        db,
        action="notification.resend",
        actor_user_id=ctx.user.id,
        merchant_id=job.merchant_id,
        app_id=job.app_id,
        target_type="notification",
        target_id=str(job.id),
    )
    db.commit()
    data = result.get("data") or {}
    return {"ok": True, "status": data.get("status")}


@router.get("/app-push")
def app_push_events(
    outcome: str | None = None,
    app_id: int | None = None,
    app_public_id: str | None = None,
    keyword: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    merchant_id = require_active_merchant(ctx)
    app = resolve_app_filter(
        db, app_public_id, app_id, merchant_id=merchant_id
    )
    stmt = select(AppPushLog).where(AppPushLog.merchant_id == merchant_id)
    if outcome:
        stmt = stmt.where(AppPushLog.outcome == outcome.strip())
    if app is not None:
        stmt = stmt.where(AppPushLog.app_id == app.id)
    if keyword and keyword.strip():
        like = f"%{keyword.strip()}%"
        payment_ids = select(Payment.id).where(
            Payment.merchant_id == merchant_id,
            or_(
                Payment.public_id.ilike(like),
                Payment.order_no.ilike(like),
                Payment.merchant_order_no.ilike(like),
            ),
        )
        stmt = stmt.where(
            or_(
                AppPushLog.mid.ilike(like),
                AppPushLog.client_ip.ilike(like),
                AppPushLog.payment_id.in_(payment_ids),
            )
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(AppPushLog.id.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    )
    return {
        "items": [_merchant_app_push_view(row, db, merchant_id) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/app-push/summary")
def app_push_summary(
    app_id: int | None = None,
    app_public_id: str | None = None,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    merchant_id = require_active_merchant(ctx)
    app = resolve_app_filter(
        db, app_public_id, app_id, merchant_id=merchant_id
    )
    stmt = select(AppPushLog.outcome, func.count()).where(
        AppPushLog.merchant_id == merchant_id
    )
    if app is not None:
        stmt = stmt.where(AppPushLog.app_id == app.id)
    stmt = stmt.group_by(AppPushLog.outcome)
    counts = {str(outcome): int(count) for outcome, count in db.execute(stmt).all()}
    last_stmt = select(func.max(AppPushLog.created_at)).where(
        AppPushLog.merchant_id == merchant_id
    )
    if app is not None:
        last_stmt = last_stmt.where(AppPushLog.app_id == app.id)
    return {
        "total": sum(counts.values()),
        "accepted": counts.get("accepted", 0),
        "signature_invalid": counts.get("signature_invalid", 0),
        "timestamp_invalid": counts.get("timestamp_invalid", 0),
        "no_order": counts.get("no_order", 0),
        "invalid_params": counts.get("invalid_params", 0),
        "merchant_not_found": counts.get("merchant_not_found", 0),
        "invalid_request": counts.get("invalid_request", 0),
        "payment_conflict": counts.get("payment_conflict", 0),
        "error": counts.get("error", 0),
        "last_received_at": iso_utc(db.scalar(last_stmt)),
    }


@router.get("/app-push/{log_id}")
def app_push_detail(
    log_id: int,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    merchant_id = require_active_merchant(ctx)
    log = db.get(AppPushLog, log_id)
    if log is None or log.merchant_id != merchant_id:
        raise not_found("appPush 记录不存在")
    data = _merchant_app_push_view(log, db, merchant_id)
    data["request"] = {
        "method": log.request_method,
        "url": log.request_url,
        "client_ip": log.client_ip,
        "headers": _json_dict(log.request_headers),
        "params": _json_dict(log.request_params),
        "body": log.request_body,
    }
    data["response"] = {
        "http_status": 200,
        "body": _json_dict(log.response_body),
        "duration_ms": log.duration_ms,
    }
    payment = db.get(Payment, log.payment_id) if log.payment_id else None
    if payment is not None and payment.merchant_id != merchant_id:
        payment = None
    data["payment"] = (
        {
            "id": payment.id,
            "public_id": payment.public_id,
            "order_no": payment.order_no,
            "merchant_order_no": payment.merchant_order_no,
            "order_amount": payment.order_amount,
            "amount": payment.amount,
            "currency": payment.currency,
            "status": payment.status,
            "channel_type": payment.channel_type,
            "qrcode_public_id": payment.qrcode_public_id,
            "qrcode_name": payment.qrcode_name,
            "qr_mode": payment.qr_mode,
            "notify_url": redact_notification_url(payment.notify_url),
            "notify_acknowledged": payment.notify_acknowledged,
            "paid_at": iso_utc(payment.paid_at),
        }
        if payment
        else None
    )
    job = db.get(NotificationJob, log.notification_job_id) if log.notification_job_id else None
    if job is not None and job.merchant_id != merchant_id:
        job = None
    data["notification"] = (
        _job_view(job, payment, db.get(MerchantApp, job.app_id))
        if job
        else None
    )
    attempts = (
        list(
            db.scalars(
                select(NotificationAttempt)
                .where(NotificationAttempt.job_id == job.id)
                .order_by(NotificationAttempt.id.asc())
            )
        )
        if job
        else []
    )
    data["notification_attempts"] = [
        {
            "id": item.id,
            "attempt_no": item.attempt_no,
            "started_at": iso_utc(item.started_at),
            "finished_at": iso_utc(item.finished_at),
            "duration_ms": item.duration_ms,
            "success": item.success,
            "response_status": item.response_status,
            "error_message": item.error_message,
        }
        for item in attempts
    ]
    return data


@router.get("/audit")
def audit(
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    require_platform(ctx, "platform:audit:read")
    rows = list(db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(150)))
    return {
        "items": [
            {
                "id": row.id,
                "actor_user_id": row.actor_user_id,
                "merchant_id": row.merchant_id,
                "action": row.action,
                "target_type": row.target_type,
                "target_id": row.target_id,
                "detail": row.detail,
                "ip_address": row.ip_address,
                "created_at": iso_utc(row.created_at),
            }
            for row in rows
        ]
    }


def _recharge_view(payment: Payment) -> dict:
    data = serialize_payment(payment)
    data["pay_url"] = pay_url(payment) if payment.status in ACTIVE_PAYMENT_STATUSES else ""
    return data


@router.get("/wallet")
def wallet_overview(
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    merchant_id = require_active_merchant(ctx)
    settings = get_recharge_settings(db)
    available, reason = recharge_availability(
        db, settings, target_merchant_id=merchant_id
    )
    public = serialize_recharge_settings(db, settings)
    return {
        "merchant_id": merchant_id,
        "merchant_name": ctx.merchant.name if ctx.merchant else "",
        "balance": wallet_balance(db, merchant_id),
        "currency": "CNY",
        "commission_rate_bps": ctx.merchant.commission_rate_bps if ctx.merchant else 0,
        "recharge": {
            "available": available,
            "unavailable_reason": reason,
            "preset_amounts": public["preset_amounts"],
            "custom_amount_enabled": public["custom_amount_enabled"],
            "min_amount": public["min_amount"],
            "max_amount": public["max_amount"],
            "channels": public["channels"],
        },
    }


@router.get("/wallet/ledger")
def wallet_ledger(
    bill_type: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    merchant_id = require_active_merchant(ctx)
    stmt = select(WalletLedger).where(WalletLedger.merchant_id == merchant_id)
    if bill_type:
        stmt = stmt.where(WalletLedger.bill_type == bill_type)
    total = int(
        db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    )
    rows = list(
        db.scalars(
            stmt.order_by(WalletLedger.created_at.desc(), WalletLedger.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "items": [serialize_ledger(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/wallet/recharges")
def wallet_recharges(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    merchant_id = require_active_merchant(ctx)
    stmt = select(Payment).where(
        Payment.business_type == "recharge",
        Payment.beneficiary_merchant_id == merchant_id,
    )
    total = int(
        db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    )
    rows = list(
        db.scalars(
            stmt.order_by(Payment.created_at.desc(), Payment.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "items": [_recharge_view(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/wallet/recharges/{payment_public_id}")
def wallet_recharge_detail(
    payment_public_id: str,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    merchant_id = require_active_merchant(ctx)
    payment = db.scalar(
        select(Payment).where(
            Payment.public_id == payment_public_id,
            Payment.business_type == "recharge",
            Payment.beneficiary_merchant_id == merchant_id,
        )
    )
    if payment is None:
        raise not_found("充值单不存在")
    return _recharge_view(payment)


@router.post("/wallet/recharges")
def create_wallet_recharge(
    payload: dict,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    merchant_id = require_active_merchant(ctx)
    if ctx.merchant is None or ctx.merchant.status != "active":
        raise conflict("当前商户未启用，不能充值", "MERCHANT_UNAVAILABLE")
    settings = get_recharge_settings(db)
    available, reason = recharge_availability(
        db, settings, target_merchant_id=merchant_id
    )
    if not available or settings is None:
        raise conflict(reason or "充值功能暂未开放", "RECHARGE_UNAVAILABLE")
    amount = validate_recharge_amount(settings, payload.get("amount"))
    channel_type = payload.get("channel_type")
    if channel_type is not None and (
        isinstance(channel_type, bool) or channel_type not in {1, 2, 4}
    ):
        raise bad_request("支付方式不正确")
    public = serialize_recharge_settings(db, settings)
    if channel_type is not None and not any(
        int(channel.get("channel_type") or 0) == channel_type
        for channel in public["channels"]
    ):
        raise conflict("充值收款方式不可用", "RECHARGE_UNAVAILABLE")
    result = gateway_request(
        "POST",
        "/internal/v1/recharges",
        {
            "beneficiary_merchant_id": merchant_id,
            "beneficiary_merchant_name": ctx.merchant.name,
            "collector_app_id": settings.collector_app_id,
            "amount": amount,
            "channel_type": channel_type,
            "request_no": str(payload.get("request_no") or ""),
        },
    )
    return result.get("data", result)
