from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError, bad_request
from app.models import NotificationJob, Payment
from app.services.notifications import resend_notification
from app.services.payments import (
    create_refund,
    payment_by_public_id,
    serialize_refund,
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

