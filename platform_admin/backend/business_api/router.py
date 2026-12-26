from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from admin_framework.core.deps import AuthContext, require_any_perm, require_perm
from admin_framework.core.exceptions import BusinessError, NotFoundError
from admin_framework.core.response import page_data, success
from admin_framework.utils.operation_log import operation_log

from app.core.crypto import new_token
from app.core.db import SessionLocal as BusinessSession
from app.core.errors import AppError
from app.core.timeutil import iso_utc, local_day_start_utc, now_utc
from app.models import (
    AppPushLog,
    AuditLog,
    BrowserSession,
    ChannelAccount,
    Merchant,
    MerchantApp,
    NotificationAttempt,
    NotificationJob,
    Payment,
    PaymentAttempt,
    QrCode,
    RechargeSettings,
    Refund,
    User,
    WalletLedger,
)
from app.services.app_scope import resolve_app_filter, resolve_app_scope
from app.services.auth import (
    generate_password,
    hash_password,
    validate_password,
    verify_password,
)
from app.services.control import (
    ensure_first_app,
    publish_app,
    republish_all,
    republish_apps,
    republish_merchant,
    serialize_merchant,
)
from app.services.internal_client import gateway_request
from app.services.notifications import redact_notification_url
from app.services.payments import (
    money_from_decimal,
    serialize_attempt,
    serialize_payment,
    serialize_refund,
)
from app.services.providers import PROVIDERS
from app.services.qrcodes import (
    create_qrcode,
    recognize_qrcode,
    replace_qrcode_image,
    serialize_qrcode,
    update_qrcode,
)
from app.services.recharge import (
    apply_settings_payload,
    get_settings as get_recharge_settings,
    serialize_settings as serialize_recharge_settings,
    validate_collector,
    validate_settings_payload,
)
from app.services.reports import overview as build_overview
from app.services.reports import statistics as build_statistics
from app.services.wallets import (
    BILL_ADMIN_GIFT,
    BILL_ADMIN_RECHARGE,
    credit_admin,
    grant_initial_gift,
    serialize_ledger,
    wallet_balance,
)

router = APIRouter(prefix="/payment-admin", tags=["支付平台运营"])


def get_business_db():
    db = BusinessSession()
    try:
        yield db
    finally:
        db.close()


def _audit(
    db: Session,
    auth: AuthContext,
    action: str,
    *,
    merchant_id: int | None = None,
    app_id: int | None = None,
    target_type: str = "",
    target_id: str = "",
    detail: str = "",
    request: Request | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=auth.user.id,
            actor_type="platform_admin",
            merchant_id=merchant_id,
            app_id=app_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id)[:80],
            detail=str(detail)[:4000],
            ip_address=(request.client.host if request and request.client else "") or "",
        )
    )


def _merchant_names(db: Session) -> dict[int, str]:
    return {row.id: row.name for row in db.scalars(select(Merchant))}


MERCHANT_USER_STATUSES = ("active", "disabled")


def _merchant_user_merchants(
    db: Session, user_ids: list[int]
) -> dict[int, list[dict]]:
    result: dict[int, list[dict]] = {user_id: [] for user_id in user_ids}
    if not user_ids:
        return result
    rows = db.scalars(
        select(Merchant)
        .where(Merchant.owner_user_id.in_(user_ids))
        .order_by(Merchant.id)
    )
    for merchant in rows:
        result[merchant.owner_user_id].append(
            {
                "merchant_id": merchant.id,
                "merchant_public_id": merchant.public_id,
                "merchant_name": merchant.name,
                "merchant_status": merchant.status,
                "created_at": iso_utc(merchant.created_at),
            }
        )
    return result


def _merchant_user_view(user: User, merchants: list[dict]) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "status": user.status,
        "last_login_at": iso_utc(user.last_login_at),
        "created_at": iso_utc(user.created_at),
        "merchant_count": len(merchants),
        "merchants": merchants,
    }


def _merchant_user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if (
        user is None
        or db.scalar(
            select(Merchant.id).where(Merchant.owner_user_id == user_id).limit(1)
        )
        is None
    ):
        raise NotFoundError("商户用户不存在")
    return user


def _merchant_password_reason(payload: dict[str, Any] | None) -> str:
    raw = (payload or {}).get("reason")
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise BusinessError("操作备注格式不正确")
    reason = raw.strip()
    if len(reason) > 500:
        raise BusinessError("操作备注不能超过 500 个字符")
    return reason


def _set_merchant_user_password(db: Session, user: User, password: str) -> int:
    new_hash = hash_password(password)
    revoked = 0
    revoked_at = now_utc()
    for browser_session in db.scalars(
        select(BrowserSession).where(
            BrowserSession.user_id == user.id,
            BrowserSession.revoked_at.is_(None),
        )
    ):
        browser_session.revoked_at = revoked_at
        revoked += 1
    user.password_hash = new_hash
    return revoked


def _audit_merchant_password_change(
    db: Session,
    auth: AuthContext,
    request: Request,
    user: User,
    *,
    action: str,
    reason: str,
    revoked_sessions: int,
) -> None:
    detail = f"{user.email}；吊销会话 {revoked_sessions} 个"
    if reason:
        detail += f"；备注：{reason}"
    _audit(
        db,
        auth,
        action,
        target_type="merchant_user",
        target_id=str(user.id),
        detail=detail,
        request=request,
    )


def _enrich_payment(db: Session, payment: Payment) -> dict:
    data = serialize_payment(payment)
    merchant = db.get(Merchant, payment.merchant_id)
    app = db.get(MerchantApp, payment.app_id)
    data["merchant_name"] = merchant.name if merchant else "未知商户"
    data["app_name"] = app.name if app else payment.app_public_id
    data["app_public_id"] = payment.app_public_id
    data["fee_bps"] = payment.fee_bps
    return data


def _enrich_refund(db: Session, refund: Refund, payment: Payment | None = None) -> dict:
    data = serialize_refund(refund)
    payment = payment or db.get(Payment, refund.payment_id)
    data["payment_public_id"] = payment.public_id if payment else None
    data["order_no"] = payment.order_no if payment else None
    data["merchant_order_no"] = payment.merchant_order_no if payment else None
    merchant = db.get(Merchant, refund.merchant_id)
    app = db.get(MerchantApp, refund.app_id)
    data["merchant_name"] = merchant.name if merchant else "未知商户"
    data["app_public_id"] = app.public_id if app else None
    data["app_name"] = app.name if app else "未知应用"
    return data


def _job_view(
    job: NotificationJob,
    payment: Payment | None = None,
    merchant: Merchant | None = None,
    app: MerchantApp | None = None,
) -> dict:
    return {
        "id": job.id,
        "event_id": job.event_id,
        "event_type": job.event_type,
        "merchant_id": job.merchant_id,
        "merchant_name": merchant.name if merchant else "未知商户",
        "app_id": job.app_id,
        "app_public_id": app.public_id if app else None,
        "app_name": app.name if app else "未知应用",
        "payment_id": job.payment_id,
        "payment_public_id": payment.public_id if payment else None,
        "order_no": payment.order_no if payment else None,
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
    except (ValueError, TypeError):
        return {}


def _attempt_view(attempt: NotificationAttempt) -> dict:
    return {
        "id": attempt.id,
        "job_id": attempt.job_id,
        "event_id": attempt.event_id,
        "attempt_no": attempt.attempt_no,
        "started_at": iso_utc(attempt.started_at),
        "finished_at": iso_utc(attempt.finished_at),
        "duration_ms": attempt.duration_ms,
        "request_method": attempt.request_method,
        "request_url": attempt.request_url,
        "request_headers": _json_dict(attempt.request_headers),
        "request_body": attempt.request_body,
        "response_status": attempt.response_status,
        "response_headers": _json_dict(attempt.response_headers),
        "response_body": attempt.response_body,
        "response_body_truncated": attempt.response_body_truncated,
        "success": attempt.success,
        "error_message": attempt.error_message,
        "created_at": iso_utc(attempt.created_at),
    }


def _app_push_view(log: AppPushLog, db: Session) -> dict:
    payment = db.get(Payment, log.payment_id) if log.payment_id else None
    merchant = db.get(Merchant, log.merchant_id) if log.merchant_id else None
    app = db.get(MerchantApp, log.app_id) if log.app_id else None
    job = db.get(NotificationJob, log.notification_job_id) if log.notification_job_id else None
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
        "merchant_id": log.merchant_id,
        "merchant_name": merchant.name if merchant else "未知商户",
        "app_id": log.app_id,
        "app_public_id": app.public_id if app else None,
        "app_name": app.name if app else ("未识别应用" if log.app_id is None else "未知应用"),
        "payment_id": log.payment_id,
        "payment_public_id": payment.public_id if payment else None,
        "order_no": payment.order_no if payment else None,
        "merchant_order_no": payment.merchant_order_no if payment else None,
        "notification_job_id": log.notification_job_id,
        "notification_status": job.status if job else None,
        "notification_attempts": job.attempts if job else 0,
        "notification_last_http_status": job.last_http_status if job else None,
        "notification_last_error": job.last_error if job else "",
        "notification_delivered_at": iso_utc(job.delivered_at) if job else None,
    }


def _channel_view(channel: ChannelAccount) -> dict:
    return {
        "id": channel.id,
        "code": channel.code,
        "display_name": channel.display_name,
        "channel_type": channel.channel_type,
        "provider": channel.provider,
        "test_provider": channel.provider == "test",
        "enabled": channel.enabled,
        "fee_bps": channel.fee_bps,
        "sort_order": channel.sort_order,
        "updated_at": iso_utc(channel.updated_at),
    }


def _page(items: list, total: int, page: int, page_size: int):
    return success(page_data(items, total, page, page_size))


@router.get("/overview", summary="平台经营概览")
def overview(
    days: int = Query(14, ge=1, le=90),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:dashboard:view")),
):
    data = build_overview(db, None, days)
    data["recent_payments"] = [_enrich_payment(db, item) for item in data["recent_payments"]]
    counts = {
        status: count
        for status, count in db.execute(
            select(Merchant.status, func.count(Merchant.id)).group_by(Merchant.status)
        ).all()
    }
    data["merchants"] = {
        "total": sum(counts.values()),
        "pending": counts.get("pending", 0),
        "active": counts.get("active", 0),
        "suspended": counts.get("suspended", 0),
    }
    data["pending_merchants"] = [
        serialize_merchant(item)
        for item in db.scalars(
            select(Merchant).where(Merchant.status == "pending").order_by(Merchant.id.desc()).limit(5)
        )
    ]
    return success(data)


@router.get("/statistics", summary="平台经营统计")
def statistics(
    days: int = Query(30, ge=1, le=90),
    channel: str | None = None,
    merchant_id: int | None = None,
    app_public_id: str | None = None,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:statistics:view")),
):
    if merchant_id is not None and db.get(Merchant, merchant_id) is None:
        raise NotFoundError("商户不存在")
    app = resolve_app_scope(db, app_public_id, merchant_id=merchant_id)
    return success(
        build_statistics(
            db,
            merchant_id,
            days=days,
            channel=channel or None,
            app_id=app.id if app else None,
        )
    )


@router.get("/merchants", summary="商户列表")
def merchants(
    status: str | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:merchant:list")),
):
    stmt = select(Merchant).order_by(Merchant.id.desc())
    if status:
        stmt = stmt.where(Merchant.status == status)
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Merchant.name.like(term),
                Merchant.public_id.like(term),
                Merchant.contact_email.like(term),
                Merchant.contact_name.like(term),
            )
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)))
    app_counts = {
        merchant_id: count
        for merchant_id, count in db.execute(
            select(MerchantApp.merchant_id, func.count(MerchantApp.id)).group_by(MerchantApp.merchant_id)
        ).all()
    }
    items = []
    for row in rows:
        item = serialize_merchant(row)
        item["apps_count"] = app_counts.get(row.id, 0)
        items.append(item)
    return _page(items, total, page, page_size)


@router.patch("/merchants/{merchant_id}/commission-rate", summary="修改商户佣金费率")
@operation_log(module="商户管理", action="修改佣金费率", perm_code="payment:merchant:rate")
def update_commission_rate(
    request: Request,
    merchant_id: int,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:merchant:rate")),
):
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise NotFoundError("商户不存在")
    raw = payload.get("commission_rate_bps")
    if isinstance(raw, bool):
        raise BusinessError("佣金费率不正确")
    try:
        rate = int(raw)
    except (TypeError, ValueError) as exc:
        raise BusinessError("佣金费率不正确") from exc
    if rate < 0 or rate > 5000:
        raise BusinessError("佣金费率必须在 0 到 5000 基点之间")
    old = merchant.commission_rate_bps
    merchant.commission_rate_bps = rate
    republish_merchant(db, merchant.id)
    _audit(
        db,
        auth,
        "merchant.commission_rate",
        merchant_id=merchant.id,
        target_type="merchant",
        target_id=merchant.public_id,
        detail=f"{old} -> {rate} bps",
        request=request,
    )
    db.commit()
    return success(serialize_merchant(merchant), "佣金费率已更新")


@router.post("/merchants/{merchant_id}/approve", summary="审核通过商户")
@operation_log(module="商户管理", action="审核通过商户", perm_code="payment:merchant:review")
def approve_merchant(
    request: Request,
    merchant_id: int,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:merchant:review")),
):
    merchant = db.scalar(
        select(Merchant).where(Merchant.id == merchant_id).with_for_update()
    )
    if merchant is None:
        raise NotFoundError("商户不存在")
    if merchant.status != "active":
        merchant.status = "active"
        merchant.approved_at = now_utc()
        merchant.review_reason = str(payload.get("reason") or "审核通过")[:500]
        republish_merchant(db, merchant.id)
        grant_initial_gift(db, merchant)
        _audit(
            db, auth, "merchant.approve", merchant_id=merchant.id,
            target_type="merchant", target_id=merchant.public_id, detail=merchant.review_reason, request=request,
        )
    default_app, created = ensure_first_app(db, merchant.id)
    if created and default_app is not None:
        _audit(
            db,
            auth,
            "app.create",
            merchant_id=merchant.id,
            app_id=default_app.id,
            target_type="app",
            target_id=default_app.public_id,
            detail="商户审批通过，自动创建默认收款应用",
            request=request,
        )
    db.commit()
    result = serialize_merchant(merchant)
    result["default_app_created"] = created
    message = "商户已启用，并已创建默认收款应用" if created else "商户已启用"
    return success(result, message)


@router.post("/merchants/{merchant_id}/suspend", summary="暂停商户")
@operation_log(module="商户管理", action="暂停商户", perm_code="payment:merchant:review")
def suspend_merchant(
    request: Request,
    merchant_id: int,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:merchant:review")),
):
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise NotFoundError("商户不存在")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise BusinessError("请填写暂停原因")
    merchant.status = "suspended"
    merchant.review_reason = reason[:500]
    republish_merchant(db, merchant.id)
    _audit(
        db, auth, "merchant.suspend", merchant_id=merchant.id,
        target_type="merchant", target_id=merchant.public_id, detail=reason, request=request,
    )
    db.commit()
    return success(serialize_merchant(merchant), "商户已暂停")


@router.get("/merchant-users", summary="商户用户列表")
def merchant_users(
    q: str | None = None,
    status: str | None = None,
    merchant_id: int | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:merchant_user:list")),
):
    owner_scope = select(Merchant.owner_user_id)
    if merchant_id:
        owner_scope = owner_scope.where(Merchant.id == merchant_id)
    stmt = select(User).where(User.id.in_(owner_scope))
    if status:
        stmt = stmt.where(User.status == status)
    if q and q.strip():
        term = f"%{q.strip()}%"
        merchant_user_ids = select(Merchant.owner_user_id).where(
            or_(Merchant.name.like(term), Merchant.public_id.like(term))
        )
        stmt = stmt.where(
            or_(
                User.email.like(term),
                User.display_name.like(term),
                User.id.in_(merchant_user_ids),
            )
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(
        db.scalars(stmt.order_by(User.id.desc()).offset((page - 1) * page_size).limit(page_size))
    )
    merchants = _merchant_user_merchants(db, [row.id for row in rows])
    items = [_merchant_user_view(row, merchants.get(row.id, [])) for row in rows]
    return _page(items, total, page, page_size)


@router.patch("/merchant-users/{user_id}/status", summary="启用或停用商户用户")
@operation_log(module="商户用户", action="启用/停用商户用户", perm_code="payment:merchant_user:manage")
def edit_merchant_user_status(
    request: Request,
    user_id: int,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:merchant_user:manage")),
):
    user = _merchant_user_or_404(db, user_id)
    status = str(payload.get("status") or "")
    if status not in MERCHANT_USER_STATUSES:
        raise BusinessError("用户状态不正确")
    reason = str(payload.get("reason") or "").strip()
    if status == "disabled" and not reason:
        raise BusinessError("请填写停用原因")
    if user.status != status:
        user.status = status
        if status == "disabled":
            revoked_at = now_utc()
            for browser_session in db.scalars(
                select(BrowserSession).where(
                    BrowserSession.user_id == user.id,
                    BrowserSession.revoked_at.is_(None),
                )
            ):
                browser_session.revoked_at = revoked_at
        _audit(
            db,
            auth,
            "merchant_user.disable" if status == "disabled" else "merchant_user.enable",
            target_type="merchant_user",
            target_id=str(user.id),
            detail=f"{user.email}：{reason}" if reason else user.email,
            request=request,
        )
        db.commit()
    merchants = _merchant_user_merchants(db, [user.id])
    return success(
        _merchant_user_view(user, merchants.get(user.id, [])),
        "商户用户已停用" if status == "disabled" else "商户用户已启用",
    )


@router.put("/merchant-users/{user_id}/password", summary="修改商户用户密码")
@operation_log(
    module="商户用户",
    action="修改商户用户密码",
    perm_code="payment:merchant_user:password",
)
def change_merchant_user_password(
    request: Request,
    user_id: int,
    payload: dict[str, Any],
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:merchant_user:password")),
):
    user = _merchant_user_or_404(db, user_id)
    new_password = payload.get("password")
    if not isinstance(new_password, str) or not new_password:
        raise BusinessError("请输入新密码")
    validate_password(new_password)
    if verify_password(new_password, user.password_hash):
        raise BusinessError("新密码不能与当前密码相同")
    reason = _merchant_password_reason(payload)
    revoked = _set_merchant_user_password(db, user, new_password)
    _audit_merchant_password_change(
        db,
        auth,
        request,
        user,
        action="merchant_user.password_change",
        reason=reason,
        revoked_sessions=revoked,
    )
    db.commit()
    return success({"revoked_sessions": revoked}, "密码已修改")


@router.post("/merchant-users/{user_id}/password/reset", summary="重置商户用户密码")
@operation_log(
    module="商户用户",
    action="重置商户用户密码",
    perm_code="payment:merchant_user:password",
)
def reset_merchant_user_password(
    request: Request,
    user_id: int,
    response: Response,
    payload: dict[str, Any] | None = None,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:merchant_user:password")),
):
    user = _merchant_user_or_404(db, user_id)
    reason = _merchant_password_reason(payload)
    generated = generate_password()
    while verify_password(generated, user.password_hash):
        generated = generate_password()
    revoked = _set_merchant_user_password(db, user, generated)
    _audit_merchant_password_change(
        db,
        auth,
        request,
        user,
        action="merchant_user.password_reset",
        reason=reason,
        revoked_sessions=revoked,
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return success(
        {"password": generated, "revoked_sessions": revoked},
        "密码已重置，请立即转交商户",
    )


@router.get("/channels", summary="支付渠道")
def channels(
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:channel:list")),
):
    rows = list(db.scalars(select(ChannelAccount).order_by(ChannelAccount.sort_order, ChannelAccount.id)))
    return success([_channel_view(item) for item in rows])


@router.patch("/channels/{channel_id}", summary="调整支付渠道")
@operation_log(module="支付渠道", action="调整支付渠道", perm_code="payment:channel:manage")
def edit_channel(
    request: Request,
    channel_id: int,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:channel:manage")),
):
    channel = db.get(ChannelAccount, channel_id)
    if channel is None:
        raise NotFoundError("渠道不存在")
    if "display_name" in payload:
        name = str(payload.get("display_name") or "").strip()
        if not name or len(name) > 60:
            raise BusinessError("渠道名称不正确")
        channel.display_name = name
    if "enabled" in payload:
        channel.enabled = bool(payload.get("enabled"))
    if "provider" in payload:
        provider = str(payload.get("provider") or "").strip()
        if provider not in PROVIDERS:
            raise BusinessError("不支持的支付渠道适配器")
        channel.provider = provider
    republish_all(db)
    _audit(
        db, auth, "channel.update", target_type="channel", target_id=channel.code,
        detail=f"enabled={channel.enabled}, provider={channel.provider}", request=request,
    )
    db.commit()
    return success({"channel": _channel_view(channel)}, "渠道已更新")


@router.get("/apps", summary="跨商户应用概览（只读）")
def apps(
    merchant_id: int | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:app:list")),
):
    stmt = select(MerchantApp).order_by(MerchantApp.id.desc())
    if merchant_id:
        stmt = stmt.where(MerchantApp.merchant_id == merchant_id)
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                MerchantApp.name.like(term),
                MerchantApp.public_id.like(term),
                MerchantApp.mid.like(term),
            )
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)))
    names = _merchant_names(db)
    channels = list(db.scalars(select(ChannelAccount).order_by(ChannelAccount.sort_order, ChannelAccount.id)))
    items = [
        {
            "id": row.id,
            "public_id": row.public_id,
            "merchant_id": row.merchant_id,
            "merchant_name": names.get(row.merchant_id, "未知商户"),
            "name": row.name,
            "status": row.status,
            "mid": row.mid,
            "key_set": bool(row.key_enc),
            "allowed_channels": [c for c in (row.allowed_channels or "").split(",") if c],
            "available_channels": [
                {"code": c.code, "display_name": c.display_name, "enabled": c.enabled} for c in channels
            ],
            "fee_bps": row.fee_bps,
            "timeout_minutes": row.timeout_minutes,
            "default_notify_url": row.default_notify_url,
            "updated_at": iso_utc(row.updated_at),
        }
        for row in rows
    ]
    return _page(items, total, page, page_size)


@router.get("/app-options", summary="筛选使用的轻量应用选项")
def app_options(
    merchant_id: int | None = None,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(
        require_any_perm(
            "payment:dashboard:view",
            "payment:statistics:view",
            "payment:payment:list",
            "payment:refund:list",
            "payment:notification:list",
            "payment:app_push:list",
            "payment:qrcode:list",
            "payment:audit:list",
        )
    ),
):
    stmt = select(MerchantApp).order_by(MerchantApp.id.desc())
    if merchant_id is not None:
        stmt = stmt.where(MerchantApp.merchant_id == merchant_id)
    return success(
        [
            {
                "public_id": row.public_id,
                "name": row.name,
                "status": row.status,
                "merchant_id": row.merchant_id,
            }
            for row in db.scalars(stmt)
        ]
    )


@router.get("/payments", summary="全平台支付订单")
def payments(
    status: str | None = None,
    q: str | None = None,
    channel: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    merchant_id: int | None = None,
    app_public_id: str | None = None,
    qrcode_public_id: str | None = None,
    business_type: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:payment:list")),
):
    stmt = select(Payment)
    if business_type in {"payment", "recharge"}:
        stmt = stmt.where(Payment.business_type == business_type)
    app = resolve_app_scope(db, app_public_id, merchant_id=merchant_id)
    if status:
        stmt = stmt.where(Payment.status == status)
    if channel:
        stmt = stmt.where(Payment.channel == channel)
    if qrcode_public_id:
        stmt = stmt.where(Payment.qrcode_public_id == qrcode_public_id.strip())
    if merchant_id:
        stmt = stmt.where(Payment.merchant_id == merchant_id)
    if app is not None:
        stmt = stmt.where(Payment.app_id == app.id)
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Payment.order_no.like(term), Payment.public_id.like(term), Payment.merchant_order_no.like(term))
        )
    if date_from:
        try:
            stmt = stmt.where(Payment.created_at >= local_day_start_utc(date_from))
        except ValueError as exc:
            raise BusinessError("开始日期格式不正确") from exc
    if date_to:
        try:
            stmt = stmt.where(Payment.created_at < local_day_start_utc(date_to) + timedelta(days=1))
        except ValueError as exc:
            raise BusinessError("结束日期格式不正确") from exc
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(
        db.scalars(stmt.order_by(Payment.created_at.desc(), Payment.id.desc()).offset((page - 1) * page_size).limit(page_size))
    )
    return _page([_enrich_payment(db, row) for row in rows], total, page, page_size)


@router.get("/payments/{payment_id}", summary="支付单详情")
def payment_detail(
    payment_id: int,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:payment:list")),
):
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise NotFoundError("支付单不存在")
    attempts = list(
        db.scalars(select(PaymentAttempt).where(PaymentAttempt.payment_id == payment.id).order_by(PaymentAttempt.id.desc()))
    )
    refunds = list(
        db.scalars(select(Refund).where(Refund.payment_id == payment.id).order_by(Refund.id.desc()))
    )
    jobs = list(
        db.scalars(select(NotificationJob).where(NotificationJob.payment_id == payment.id).order_by(NotificationJob.id.desc()))
    )
    data = _enrich_payment(db, payment)
    data["attempts"] = [serialize_attempt(item) for item in attempts]
    data["refunds"] = [_enrich_refund(db, item, payment) for item in refunds]
    data["notifications"] = [_job_view(item, payment) for item in jobs]
    remaining = payment.amount - payment.refunded_amount - payment.refund_pending_amount
    data["can_refund"] = (
        payment.business_type != "recharge"
        and payment.status == "succeeded"
        and remaining > 0
        and (auth.is_superadmin or "payment:refund:create" in auth.permissions)
    )
    return success({"payment": data})


@router.post("/payments/{payment_id}/refund", summary="平台发起退款")
@operation_log(module="退款管理", action="平台发起退款", perm_code="payment:refund:create")
def refund_payment(
    request: Request,
    payment_id: int,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:refund:create")),
):
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise NotFoundError("支付单不存在")
    amount = payload.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise BusinessError("退款金额必须是大于零的整数分")
    result = gateway_request(
        "POST",
        f"/internal/v1/payments/{payment.public_id}/refunds",
        {"amount": amount, "reason": str(payload.get("reason") or "")[:300]},
    )
    _audit(
        db, auth, "payment.refund", merchant_id=payment.merchant_id,
        app_id=payment.app_id,
        target_type="payment", target_id=payment.public_id, detail=f"amount={amount}", request=request,
    )
    db.commit()
    data = result.get("data") or {}
    data["payment_id"] = payment.public_id
    return success({"refund": data}, "退款申请已提交")


@router.get("/refunds", summary="全平台退款记录")
def refunds(
    status: str | None = None,
    merchant_id: int | None = None,
    app_public_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:refund:list")),
):
    stmt = select(Refund)
    app = resolve_app_scope(db, app_public_id, merchant_id=merchant_id)
    if status:
        stmt = stmt.where(Refund.status == status)
    if merchant_id:
        stmt = stmt.where(Refund.merchant_id == merchant_id)
    if app is not None:
        stmt = stmt.where(Refund.app_id == app.id)
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(
        db.scalars(stmt.order_by(Refund.id.desc()).offset((page - 1) * page_size).limit(page_size))
    )
    return _page([_enrich_refund(db, row) for row in rows], total, page, page_size)


@router.get("/notifications", summary="全平台通知记录")
def notifications(
    status: str | None = None,
    merchant_id: int | None = None,
    app_id: int | None = None,
    app_public_id: str | None = None,
    event_type: str | None = None,
    keyword: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:notification:list")),
):
    stmt = select(NotificationJob)
    app = resolve_app_filter(
        db, app_public_id, app_id, merchant_id=merchant_id
    )
    if status:
        stmt = stmt.where(NotificationJob.status == status)
    if merchant_id:
        stmt = stmt.where(NotificationJob.merchant_id == merchant_id)
    if app is not None:
        stmt = stmt.where(NotificationJob.app_id == app.id)
    if event_type:
        stmt = stmt.where(NotificationJob.event_type == event_type.strip())
    if keyword and keyword.strip():
        like = f"%{keyword.strip()}%"
        payment_ids = select(Payment.id).where(
            or_(
                Payment.public_id.ilike(like),
                Payment.order_no.ilike(like),
                Payment.merchant_order_no.ilike(like),
            )
        )
        stmt = stmt.where(
            or_(NotificationJob.event_id.ilike(like), NotificationJob.payment_id.in_(payment_ids))
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(
        db.scalars(stmt.order_by(NotificationJob.id.desc()).offset((page - 1) * page_size).limit(page_size))
    )
    items = [
        _job_view(
            row,
            db.get(Payment, row.payment_id),
            db.get(Merchant, row.merchant_id),
            db.get(MerchantApp, row.app_id),
        )
        for row in rows
    ]
    return _page(items, total, page, page_size)


@router.get("/notifications/summary", summary="异步通知状态汇总")
def notification_summary(
    merchant_id: int | None = None,
    app_id: int | None = None,
    app_public_id: str | None = None,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:notification:list")),
):
    stmt = select(NotificationJob.status, func.count())
    app = resolve_app_filter(
        db, app_public_id, app_id, merchant_id=merchant_id
    )
    if merchant_id:
        stmt = stmt.where(NotificationJob.merchant_id == merchant_id)
    if app is not None:
        stmt = stmt.where(NotificationJob.app_id == app.id)
    stmt = stmt.group_by(NotificationJob.status)
    counts = {
        str(status): int(count) for status, count in db.execute(stmt).all()
    }
    return success(
        {
            "total": sum(counts.values()),
            "pending": counts.get("pending", 0),
            "delivering": counts.get("delivering", 0),
            "retrying": counts.get("retrying", 0),
            "delivered": counts.get("delivered", 0),
            "failed": counts.get("failed", 0),
        }
    )


@router.get("/notifications/{job_id}", summary="通知投递详情与过程数据包")
def notification_detail(
    job_id: int,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:notification:list")),
):
    job = db.get(NotificationJob, job_id)
    if job is None:
        raise NotFoundError("通知任务不存在")
    payment = db.get(Payment, job.payment_id)
    merchant = db.get(Merchant, job.merchant_id)
    app = db.get(MerchantApp, job.app_id)
    attempts = list(
        db.scalars(
            select(NotificationAttempt)
            .where(NotificationAttempt.job_id == job.id)
            .order_by(NotificationAttempt.id.asc())
        )
    )
    data = _job_view(job, payment, merchant, app)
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
            "qrcode_public_id": payment.qrcode_public_id,
            "qrcode_name": payment.qrcode_name,
            "qr_mode": payment.qr_mode,
            "notify_acknowledged": payment.notify_acknowledged,
            "notify_url": redact_notification_url(payment.notify_url),
        }
        if payment
        else None
    )
    data["merchant"] = {"id": merchant.id, "name": merchant.name} if merchant else None
    data["app"] = {"id": app.id, "name": app.name} if app else None
    data["current_request"] = {
        "method": "GET",
        "url": redact_notification_url(job.request_url),
        "request_body": "",
    }
    data["attempt_count"] = job.attempts
    data["attempts"] = [_attempt_view(item) for item in attempts]
    return success(data)


@router.post("/notifications/{job_id}/resend", summary="重发通知")
@operation_log(module="通知管理", action="重发通知", perm_code="payment:notification:resend")
def resend(
    request: Request,
    job_id: int,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:notification:resend")),
):
    job = db.get(NotificationJob, job_id)
    if job is None:
        raise NotFoundError("通知任务不存在")
    gateway_request("POST", f"/internal/v1/notifications/{job.id}/resend")
    _audit(
        db, auth, "notification.resend", merchant_id=job.merchant_id,
        app_id=job.app_id,
        target_type="notification", target_id=str(job.id), request=request,
    )
    db.commit()
    return success(None, "已重新排入通知队列")


@router.get("/app-push", summary="移动 App 收款通知 appPush 监控")
def app_push_events(
    outcome: str | None = None,
    merchant_id: int | None = None,
    app_id: int | None = None,
    app_public_id: str | None = None,
    keyword: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:app_push:list")),
):
    stmt = select(AppPushLog)
    app = resolve_app_filter(
        db, app_public_id, app_id, merchant_id=merchant_id
    )
    if outcome:
        stmt = stmt.where(AppPushLog.outcome == outcome.strip())
    if merchant_id:
        stmt = stmt.where(AppPushLog.merchant_id == merchant_id)
    if app is not None:
        stmt = stmt.where(AppPushLog.app_id == app.id)
    if keyword and keyword.strip():
        like = f"%{keyword.strip()}%"
        payment_ids = select(Payment.id).where(
            or_(
                Payment.public_id.ilike(like),
                Payment.order_no.ilike(like),
                Payment.merchant_order_no.ilike(like),
            )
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
    return _page([_app_push_view(row, db) for row in rows], total, page, page_size)


@router.get("/app-push/summary", summary="appPush 接收结果汇总")
def app_push_summary(
    merchant_id: int | None = None,
    app_id: int | None = None,
    app_public_id: str | None = None,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:app_push:list")),
):
    stmt = select(AppPushLog.outcome, func.count())
    app = resolve_app_filter(
        db, app_public_id, app_id, merchant_id=merchant_id
    )
    if merchant_id:
        stmt = stmt.where(AppPushLog.merchant_id == merchant_id)
    if app is not None:
        stmt = stmt.where(AppPushLog.app_id == app.id)
    stmt = stmt.group_by(AppPushLog.outcome)
    counts = {str(outcome): int(count) for outcome, count in db.execute(stmt).all()}
    last_stmt = select(func.max(AppPushLog.created_at))
    if merchant_id:
        last_stmt = last_stmt.where(AppPushLog.merchant_id == merchant_id)
    if app is not None:
        last_stmt = last_stmt.where(AppPushLog.app_id == app.id)
    last_at = db.scalar(last_stmt)
    return success(
        {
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
            "last_received_at": iso_utc(last_at),
        }
    )


@router.get("/app-push/protocol", summary="AppPush 协议文档（仅平台管理员）")
def app_push_protocol(
    auth: AuthContext = Depends(require_perm("payment:app_push:docs")),
):
    path = Path(__file__).resolve().parents[2] / "docs" / "app-push-protocol.md"
    if not path.is_file():
        raise NotFoundError("AppPush 协议文档不存在")
    return success(
        {
            "title": "微码支付移动端 AppPush 监控协议",
            "format": "markdown",
            "markdown": path.read_text(encoding="utf-8"),
            "admin_only": True,
        }
    )


@router.get("/app-push/{log_id}", summary="appPush 请求数据包与处理详情")
def app_push_detail(
    log_id: int,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:app_push:list")),
):
    log = db.get(AppPushLog, log_id)
    if log is None:
        raise NotFoundError("appPush 记录不存在")
    data = _app_push_view(log, db)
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
    data["notification"] = (
        _job_view(
            job,
            payment,
            db.get(Merchant, job.merchant_id),
            db.get(MerchantApp, job.app_id),
        )
        if job
        else None
    )
    data["notification_attempts"] = (
        [
            _attempt_view(item)
            for item in db.scalars(
                select(NotificationAttempt)
                .where(NotificationAttempt.job_id == job.id)
                .order_by(NotificationAttempt.id.asc())
            )
        ]
        if job
        else []
    )
    return success(data)


def _qr_names(db: Session) -> dict[int, str]:
    return {row.id: row.name for row in db.scalars(select(Merchant))}


def _qr_apps(db: Session, rows: list[QrCode]) -> dict[int, MerchantApp]:
    ids = {row.app_id for row in rows if row.app_id is not None}
    if not ids:
        return {}
    return {
        app.id: app
        for app in db.scalars(select(MerchantApp).where(MerchantApp.id.in_(ids)))
    }


@router.get("/qrcodes", summary="二维码资产")
def qrcodes(
    q: str | None = None,
    channel: str | None = None,
    status: str | None = None,
    merchant_id: int | None = None,
    app_public_id: str | None = None,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:qrcode:list")),
):
    stmt = select(QrCode).order_by(QrCode.id.desc())
    app = resolve_app_scope(db, app_public_id, merchant_id=merchant_id)
    if channel:
        stmt = stmt.where(QrCode.channel == channel)
    if status:
        stmt = stmt.where(QrCode.status == status)
    if merchant_id:
        stmt = stmt.where(QrCode.merchant_id == merchant_id)
    if app is not None:
        stmt = stmt.where(QrCode.app_id == app.id)
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(or_(QrCode.name.like(term), QrCode.content.like(term), QrCode.remark.like(term)))
    rows = list(db.scalars(stmt))
    names = _qr_names(db)
    apps = _qr_apps(db, rows)
    return success(
        [
            serialize_qrcode(
                row,
                names.get(row.merchant_id, ""),
                apps.get(row.app_id),
            )
            for row in rows
        ]
    )


def _read_upload(file: UploadFile) -> bytes:
    data = file.file.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise BusinessError("二维码图片不能超过 2MB")
    return data


@router.post("/qrcodes", summary="新增商户二维码")
@operation_log(module="二维码管理", action="新增二维码", perm_code="payment:qrcode:manage")
def new_qrcode(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(...),
    channel: str = Form("wechat_qr"),
    amount_mode: str = Form("any"),
    fixed_amount_yuan: str = Form(""),
    content: str = Form(""),
    remark: str = Form(""),
    merchant_id: int = Form(...),
    app_public_id: str = Form(""),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:qrcode:manage")),
):
    fixed_amount = money_from_decimal(fixed_amount_yuan) if amount_mode == "fixed" else None
    if not (app_public_id or "").strip():
        raise BusinessError("请选择所属应用")
    app = resolve_app_scope(db, app_public_id, merchant_id=merchant_id)
    if app is None:
        raise BusinessError("请选择所属应用")
    qr, recognition = create_qrcode(
        db,
        merchant_id=merchant_id,
        name=name,
        channel=channel,
        amount_mode=amount_mode,
        fixed_amount=fixed_amount,
        content=content,
        remark=remark,
        image_bytes=_read_upload(file),
        content_type=file.content_type or "",
        created_by_user_id=auth.user.id,
        app_id=app.id,
    )
    republish_apps(db, [qr.app_id])
    _audit(
        db, auth, "qrcode.create", merchant_id=qr.merchant_id,
        app_id=qr.app_id,
        target_type="qrcode", target_id=qr.public_id, detail=qr.name, request=request,
    )
    db.commit()
    return success({"qrcode": serialize_qrcode(qr, _qr_names(db).get(qr.merchant_id, ""), app), "recognition": recognition}, "二维码已保存并识别")


@router.patch("/qrcodes/{qr_id}", summary="编辑二维码")
@operation_log(module="二维码管理", action="编辑二维码", perm_code="payment:qrcode:manage")
def edit_qrcode(
    request: Request,
    qr_id: int,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:qrcode:manage")),
):
    qr = db.get(QrCode, qr_id)
    if qr is None:
        raise NotFoundError("二维码不存在")
    old_app = db.get(MerchantApp, qr.app_id)
    old_app_id = qr.app_id
    if "app_public_id" in payload:
        raw = payload.get("app_public_id")
        if not raw:
            raise BusinessError("二维码必须归属一个应用")
        new_owner = resolve_app_scope(
            db, str(raw), merchant_id=qr.merchant_id
        )
        if new_owner is None:
            raise BusinessError("二维码必须归属一个应用")
        if new_owner.id != qr.app_id and new_owner.status != "active":
            raise BusinessError("目标应用已停用")
        qr.app_id = new_owner.id
    fixed_amount = payload.get("fixed_amount")
    if fixed_amount is not None and (isinstance(fixed_amount, bool) or not isinstance(fixed_amount, int) or fixed_amount <= 0):
        raise BusinessError("固定金额必须使用大于零的整数分")
    update_qrcode(db, qr, payload, fixed_amount=fixed_amount)
    current_app = db.get(MerchantApp, qr.app_id)
    republish_apps(db, [old_app_id, qr.app_id])
    _audit(
        db, auth, "qrcode.update", merchant_id=qr.merchant_id,
        app_id=qr.app_id,
        target_type="qrcode", target_id=qr.public_id,
        detail=(
            f"{qr.name}；归属 {old_app.name if old_app else '未知应用'}"
            f" -> {current_app.name if current_app else '未知应用'}"
            if old_app_id != qr.app_id
            else qr.name
        ),
        request=request,
    )
    db.commit()
    return success({"qrcode": serialize_qrcode(qr, _qr_names(db).get(qr.merchant_id, ""), current_app)}, "二维码已更新")


@router.post("/qrcodes/{qr_id}/recognize", summary="重新识别二维码")
@operation_log(module="二维码管理", action="重新识别二维码", perm_code="payment:qrcode:manage")
def recognize(
    request: Request,
    qr_id: int,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:qrcode:manage")),
):
    qr = db.get(QrCode, qr_id)
    if qr is None:
        raise NotFoundError("二维码不存在")
    recognition = recognize_qrcode(db, qr)
    republish_apps(db, [qr.app_id])
    _audit(
        db, auth, "qrcode.recognize", merchant_id=qr.merchant_id,
        app_id=qr.app_id,
        target_type="qrcode", target_id=qr.public_id, detail=qr.name, request=request,
    )
    db.commit()
    return success({"qrcode": serialize_qrcode(qr, _qr_names(db).get(qr.merchant_id, ""), db.get(MerchantApp, qr.app_id)), "recognition": recognition})


@router.post("/qrcodes/{qr_id}/image", summary="替换二维码图片")
@operation_log(module="二维码管理", action="替换二维码图片", perm_code="payment:qrcode:manage")
def replace_image(
    request: Request,
    qr_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:qrcode:manage")),
):
    qr = db.get(QrCode, qr_id)
    if qr is None:
        raise NotFoundError("二维码不存在")
    recognition = replace_qrcode_image(db, qr, _read_upload(file), file.content_type or "")
    republish_apps(db, [qr.app_id])
    _audit(
        db, auth, "qrcode.replace_image", merchant_id=qr.merchant_id,
        app_id=qr.app_id,
        target_type="qrcode", target_id=qr.public_id, detail=qr.name, request=request,
    )
    db.commit()
    return success({"qrcode": serialize_qrcode(qr, _qr_names(db).get(qr.merchant_id, ""), db.get(MerchantApp, qr.app_id)), "recognition": recognition})


@router.get("/qrcodes/{qr_id}/image", summary="读取二维码图片")
def qrcode_image(
    qr_id: int,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:qrcode:list")),
):
    qr = db.get(QrCode, qr_id)
    if qr is None:
        raise NotFoundError("二维码不存在")
    return Response(content=qr.image_data, media_type=qr.image_mime, headers={"Cache-Control": "private, max-age=300"})


@router.delete("/qrcodes/{qr_id}", summary="删除二维码")
@operation_log(module="二维码管理", action="删除二维码", perm_code="payment:qrcode:manage")
def delete_qrcode(
    request: Request,
    qr_id: int,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:qrcode:manage")),
):
    qr = db.get(QrCode, qr_id)
    if qr is None:
        raise NotFoundError("二维码不存在")
    merchant_id, public_id, name, app_id = qr.merchant_id, qr.public_id, qr.name, qr.app_id
    db.delete(qr)
    db.flush()
    republish_apps(db, [app_id])
    _audit(
        db, auth, "qrcode.delete", merchant_id=merchant_id,
        app_id=app_id,
        target_type="qrcode", target_id=public_id, detail=name, request=request,
    )
    db.commit()
    return success(None, "二维码已删除")


@router.get("/audit", summary="业务操作审计")
def audit(
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=200),
    merchant_id: int | None = None,
    app_public_id: str | None = None,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:audit:list")),
):
    app = resolve_app_scope(db, app_public_id, merchant_id=merchant_id)
    stmt = select(AuditLog)
    if merchant_id is not None:
        stmt = stmt.where(AuditLog.merchant_id == merchant_id)
    if app is not None:
        stmt = stmt.where(AuditLog.app_id == app.id)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(AuditLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    names = _merchant_names(db)
    app_ids = {row.app_id for row in rows if row.app_id is not None}
    apps = (
        {
            row.id: row
            for row in db.scalars(
                select(MerchantApp).where(MerchantApp.id.in_(app_ids))
            )
        }
        if app_ids
        else {}
    )
    items = [
        {
            "id": row.id,
            "actor_user_id": row.actor_user_id,
            "actor_type": row.actor_type,
            "merchant_id": row.merchant_id,
            "merchant_name": names.get(row.merchant_id, ""),
            "app_id": row.app_id,
            "app_public_id": apps[row.app_id].public_id if row.app_id in apps else None,
            "app_name": apps[row.app_id].name if row.app_id in apps else "",
            "action": row.action,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "detail": row.detail,
            "ip_address": row.ip_address,
            "created_at": iso_utc(row.created_at),
        }
        for row in rows
    ]
    return _page(items, total, page, page_size)


@router.get("/recharge-settings", summary="充值设置")
def recharge_settings_detail(
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:recharge:config")),
):
    settings = get_recharge_settings(db)
    return success(serialize_recharge_settings(db, settings))


@router.put("/recharge-settings", summary="保存充值设置")
@operation_log(module="充值设置", action="保存充值设置", perm_code="payment:recharge:config")
def recharge_settings_save(
    request: Request,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:recharge:config")),
):
    values = validate_settings_payload(payload)
    _merchant, app = validate_collector(
        db, values["collector_merchant_id"], values["collector_app_id"]
    )
    settings = get_recharge_settings(db)
    if settings is None:
        settings = RechargeSettings()
        db.add(settings)
    apply_settings_payload(
        settings,
        values,
        admin_id=auth.user.id,
        admin_name=getattr(auth.user, "nickname", "") or "平台管理员",
    )
    publish_app(db, app)
    _audit(
        db,
        auth,
        "recharge.settings.update",
        merchant_id=values["collector_merchant_id"],
        app_id=values["collector_app_id"],
        target_type="recharge_settings",
        target_id=str(settings.id or ""),
        detail=f"enabled={values['enabled']};presets={values['preset_amounts']}",
        request=request,
    )
    db.commit()
    return success(serialize_recharge_settings(db, settings), "充值设置已保存")


@router.get("/wallets", summary="商户账户列表")
def merchant_wallets(
    q: str | None = None,
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:wallet:list")),
):
    stmt = select(Merchant).order_by(Merchant.id.desc())
    if status:
        stmt = stmt.where(Merchant.status == status)
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Merchant.name.like(term),
                Merchant.public_id.like(term),
                Merchant.contact_email.like(term),
            )
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)))
    owner_ids = {row.owner_user_id for row in rows}
    owners = (
        {user.id: user for user in db.scalars(select(User).where(User.id.in_(owner_ids)))}
        if owner_ids
        else {}
    )
    items = []
    for row in rows:
        owner = owners.get(row.owner_user_id)
        items.append(
            {
                **serialize_merchant(row),
                "owner_email": owner.email if owner else "",
                "owner_display_name": owner.display_name if owner else "",
                "balance": wallet_balance(db, row.id),
                "currency": "CNY",
            }
        )
    return _page(items, total, page, page_size)


@router.get("/wallets/{merchant_id}/ledger", summary="商户账户变动记录")
def merchant_wallet_ledger(
    merchant_id: int,
    bill_type: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:wallet:list")),
):
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise NotFoundError("商户不存在")
    stmt = select(WalletLedger).where(WalletLedger.merchant_id == merchant_id)
    if bill_type:
        stmt = stmt.where(WalletLedger.bill_type == bill_type)
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(WalletLedger.created_at.desc(), WalletLedger.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return _page([serialize_ledger(row) for row in rows], total, page, page_size)


def _manual_credit(
    db: Session,
    auth: AuthContext,
    *,
    merchant: Merchant,
    amount: int,
    bill_type: str,
    reason: str,
    evidence_no: str,
    request_id: str,
) -> tuple[dict, bool]:
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise BusinessError("金额必须大于零")
    if amount > 100_000_000:
        raise BusinessError("单笔金额不能超过 100 万元")
    if len(reason) > 300:
        raise BusinessError("原因不能超过 300 个字符")
    if len(evidence_no) > 120:
        raise BusinessError("凭证号不能超过 120 个字符")
    request_id = (request_id or "").strip()
    if not request_id:
        request_id = new_token("", 16)
    if len(request_id) > 80:
        raise BusinessError("请求编号过长")
    idempotency_key = f"{bill_type}:{merchant.id}:{request_id}"
    existing = db.scalar(
        select(WalletLedger).where(WalletLedger.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return {
            "balance": wallet_balance(db, merchant.id),
            "entry": serialize_ledger(existing),
        }, False
    entry = credit_admin(
        db,
        merchant_id=merchant.id,
        amount=amount,
        bill_type=bill_type,
        idempotency_key=idempotency_key,
        evidence_no=evidence_no,
        operator_admin_id=auth.user.id,
        operator_name=getattr(auth.user, "nickname", "") or "平台管理员",
        reason=reason,
    )
    return {
        "balance": wallet_balance(db, merchant.id),
        "entry": serialize_ledger(entry),
    }, True


@router.post("/wallets/{merchant_id}/manual-recharge", summary="管理员手工充值")
@operation_log(module="商户账户", action="手工充值", perm_code="payment:wallet:manage")
def manual_recharge(
    request: Request,
    merchant_id: int,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:wallet:manage")),
):
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise NotFoundError("商户不存在")
    data, created = _manual_credit(
        db,
        auth,
        merchant=merchant,
        amount=payload.get("amount"),
        bill_type=BILL_ADMIN_RECHARGE,
        reason=str(payload.get("reason") or "").strip(),
        evidence_no=str(payload.get("evidence_no") or "").strip(),
        request_id=str(payload.get("request_id") or ""),
    )
    if created:
        _audit(
            db,
            auth,
            "wallet.manual_recharge",
            merchant_id=merchant.id,
            target_type="merchant_wallet",
            target_id=str(merchant.id),
            detail=f"amount={payload.get('amount')};evidence={data['entry'].get('evidence_no', '')}",
            request=request,
        )
        db.commit()
    return success(data, "手工充值成功" if created else "请求已处理")


@router.post("/wallets/{merchant_id}/manual-gift", summary="管理员手工赠送")
@operation_log(module="商户账户", action="手工赠送", perm_code="payment:wallet:manage")
def manual_gift(
    request: Request,
    merchant_id: int,
    payload: dict,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("payment:wallet:manage")),
):
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise NotFoundError("商户不存在")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise BusinessError("请填写赠送原因")
    data, created = _manual_credit(
        db,
        auth,
        merchant=merchant,
        amount=payload.get("amount"),
        bill_type=BILL_ADMIN_GIFT,
        reason=reason,
        evidence_no="",
        request_id=str(payload.get("request_id") or ""),
    )
    if created:
        _audit(
            db,
            auth,
            "wallet.manual_gift",
            merchant_id=merchant.id,
            target_type="merchant_wallet",
            target_id=str(merchant.id),
            detail=f"amount={payload.get('amount')};reason={reason}",
            request=request,
        )
        db.commit()
    return success(data, "手工赠送成功" if created else "请求已处理")
