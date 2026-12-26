from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError, bad_request
from app.models import AppPublication, NotificationJob, Payment
from app.services.notifications import resend_notification
from app.services.payments import (
    create_recharge_order,
    create_refund,
    pay_url,
    payment_by_public_id,
    serialize_payment,
    serialize_refund,
    supplement_payment,
)

router = APIRouter(prefix="/internal/v1")


def verify_service(
    x_service_token: str = Header(default="", alias="X-Service-Token"),
) -> None:
    if not x_service_token or not hmac.compare_digest(
        x_service_token, get_settings().service_token
    ):
        raise HTTPException(status_code=403, detail="服务身份无效")


@router.post("/payments/{payment_id}/refunds", dependencies=[Depends(verify_service)])
def internal_refund(
    payment_id: str,
    payload: dict,
    db: Session = Depends(get_db),
):
    try:
        payment = payment_by_public_id(db, payment_id)
    except AppError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc
    amount = payload.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise HTTPException(status_code=400, detail="退款金额不正确")
    try:
        refund = create_refund(
            db,
            payment,
            amount=amount,
            reason=str(payload.get("reason") or "")[:300],
        )
        db.commit()
    except AppError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"data": serialize_refund(refund)}


@router.post("/payments/{payment_id}/supplement", dependencies=[Depends(verify_service)])
def internal_supplement(
    payment_id: str,
    payload: dict,
    db: Session = Depends(get_db),
):
    try:
        payment = payment_by_public_id(db, payment_id)
    except AppError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc

    raw_reason = payload.get("reason")
    reason = raw_reason.strip() if isinstance(raw_reason, str) else ""
    if not reason or len(reason) > 300:
        raise HTTPException(status_code=400, detail="补单原因不能为空且不能超过 300 个字符")
    raw_evidence = payload.get("evidence_no")
    if raw_evidence is not None and not isinstance(raw_evidence, str):
        raise HTTPException(status_code=400, detail="凭证号格式不正确")
    evidence_no = (raw_evidence or "").strip()
    if len(evidence_no) > 120:
        raise HTTPException(status_code=400, detail="凭证号不能超过 120 个字符")
    operator_user_id = payload.get("operator_user_id")
    if operator_user_id is not None and (
        isinstance(operator_user_id, bool) or not isinstance(operator_user_id, int)
    ):
        raise HTTPException(status_code=400, detail="操作人信息不正确")
    operator_email = payload.get("operator_email") or ""
    operator_display_name = payload.get("operator_display_name") or ""
    if not isinstance(operator_email, str) or len(operator_email) > 255:
        raise HTTPException(status_code=400, detail="操作人邮箱格式不正确")
    if not isinstance(operator_display_name, str) or len(operator_display_name) > 80:
        raise HTTPException(status_code=400, detail="操作人姓名格式不正确")

    try:
        payment, job_id = supplement_payment(
            db,
            payment,
            reason=reason,
            evidence_no=evidence_no,
            operator_user_id=operator_user_id,
            operator_email=operator_email.strip(),
            operator_display_name=operator_display_name.strip(),
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {
        "data": {
            "payment": serialize_payment(payment),
            "notification_job_id": job_id,
        }
    }


@router.post("/notifications/{job_id}/resend", dependencies=[Depends(verify_service)])
def internal_resend(job_id: int, db: Session = Depends(get_db)):
    job = db.get(NotificationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="通知任务不存在")
    resend_notification(db, job)
    db.commit()
    return {"data": {"id": job.id, "status": job.status}}


@router.post("/workers/drain-once", dependencies=[Depends(verify_service)])
def internal_worker_once(db: Session = Depends(get_db)):
    """仅供测试和运营排障触发一次任务扫描，不作为常驻任务的替代。"""
    from app.services.notifications import run_worker_once
    from app.services.payments import expire_due_payments

    expired = expire_due_payments(db)
    db.commit()
    delivered = run_worker_once(db, limit=50)
    return {"data": {"expired": expired, "processed": delivered}}



@router.post("/recharges", dependencies=[Depends(verify_service)])
def internal_create_recharge(payload: dict, db: Session = Depends(get_db)):
    beneficiary_merchant_id = payload.get("beneficiary_merchant_id")
    collector_app_id = payload.get("collector_app_id")
    amount = payload.get("amount")
    if (
        isinstance(beneficiary_merchant_id, bool)
        or not isinstance(beneficiary_merchant_id, int)
        or beneficiary_merchant_id <= 0
    ):
        raise HTTPException(status_code=400, detail="充值商户不正确")
    if (
        isinstance(collector_app_id, bool)
        or not isinstance(collector_app_id, int)
        or collector_app_id <= 0
    ):
        raise HTTPException(status_code=400, detail="充值收款配置不正确")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise HTTPException(status_code=400, detail="充值金额不正确")
    channel_type = payload.get("channel_type")
    if channel_type is not None:
        if isinstance(channel_type, bool) or not isinstance(channel_type, int):
            raise HTTPException(status_code=400, detail="支付方式不正确")
    publication = db.get(AppPublication, collector_app_id)
    if publication is None:
        raise HTTPException(status_code=404, detail="充值收款配置不存在")
    try:
        payment = create_recharge_order(
            db,
            publication,
            beneficiary_merchant_id=beneficiary_merchant_id,
            amount=amount,
            beneficiary_merchant_name=str(payload.get("beneficiary_merchant_name") or ""),
            channel_type=channel_type,
            request_no=str(payload.get("request_no") or ""),
        )
        db.commit()
        db.refresh(payment)
    except AppError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {
        "data": {
            "payment": serialize_payment(payment),
            "pay_url": pay_url(payment),
        }
    }
