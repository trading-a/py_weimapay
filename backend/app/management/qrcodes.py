from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import bad_request, forbidden, not_found
from app.management.deps import csrf_auth, get_auth, require_platform
from app.models import Merchant, QrCode
from app.services.auth import AuthContext, add_audit
from app.services.payments import money_from_decimal
from app.services.qrcodes import (
    create_qrcode,
    recognize_qrcode,
    replace_qrcode_image,
    serialize_qrcode,
    update_qrcode,
)

router = APIRouter(prefix="/api/console/qrcodes")


def _scope_query(query, ctx: AuthContext):  # noqa: ANN001
    if ctx.is_platform:
        return query
    return query.where(QrCode.merchant_id == ctx.merchant_id)


def _require_read(ctx: AuthContext) -> None:
    if ctx.is_platform:
        require_platform(ctx, "platform:qrcodes:read")
    elif "merchant:qrcodes:read" not in ctx.permissions:
        raise forbidden("没有查看二维码的权限")


def _require_manage(ctx: AuthContext) -> None:
    if ctx.is_platform:
        require_platform(ctx, "platform:qrcodes:manage")
    elif ctx.merchant_id is None or "merchant:qrcodes:manage" not in ctx.permissions:
        raise forbidden("没有管理二维码的权限")


def _qr_for_scope(db: Session, ctx: AuthContext, qr_id: int) -> QrCode:
    qr = db.get(QrCode, qr_id)
    if qr is None:
        raise not_found("二维码不存在")
    if not ctx.is_platform and qr.merchant_id != ctx.merchant_id:
        raise not_found("二维码不存在")
    return qr


def _merchant_names(db: Session, rows: list[QrCode]) -> dict[int, str]:
    ids = {row.merchant_id for row in rows}
    if not ids:
        return {}
    return {
        merchant.id: merchant.name
        for merchant in db.scalars(select(Merchant).where(Merchant.id.in_(ids)))
    }


def _read_upload(file: UploadFile) -> bytes:
    max_bytes = get_settings().qrcode_max_bytes
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise bad_request("二维码图片不能超过 2MB")
    return data


@router.get("")
def list_qrcodes(
    q: str | None = None,
    channel: str | None = None,
    status: str | None = None,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    _require_read(ctx)
    scoped = _scope_query(select(QrCode), ctx)
    all_rows = list(db.scalars(scoped))
    names = _merchant_names(db, all_rows)
    stmt = scoped
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                QrCode.name.like(term),
                QrCode.content.like(term),
                QrCode.decoded_text.like(term),
                QrCode.remark.like(term),
            )
        )
    if channel:
        stmt = stmt.where(QrCode.channel == channel)
    if status:
        if status not in {"active", "disabled"}:
            raise bad_request("二维码状态不正确")
        stmt = stmt.where(QrCode.status == status)
    rows = list(db.scalars(stmt.order_by(QrCode.id.desc())))
    return {
        "items": [serialize_qrcode(row, names.get(row.merchant_id, "")) for row in rows],
        "summary": {
            "total": len(all_rows),
            "active": sum(1 for row in all_rows if row.status == "active"),
            "fixed": sum(1 for row in all_rows if row.amount_mode == "fixed"),
            "recognized": sum(1 for row in all_rows if row.decoded_text or row.ocr_text),
        },
    }


@router.post("")
def new_qrcode(
    file: UploadFile = File(...),
    name: str = Form(...),
    channel: str = Form("wechat_qr"),
    amount_mode: str = Form("any"),
    fixed_amount_yuan: str = Form(""),
    content: str = Form(""),
    remark: str = Form(""),
    merchant_id: str = Form(""),
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    _require_manage(ctx)
    if ctx.is_platform:
        try:
            target_merchant_id = int(merchant_id)
        except (TypeError, ValueError) as exc:
            raise bad_request("平台管理员新增二维码时需要选择所属商户") from exc
    else:
        target_merchant_id = int(ctx.merchant_id or 0)
    fixed_amount = None
    if amount_mode == "fixed":
        fixed_amount = money_from_decimal(fixed_amount_yuan)
    data = _read_upload(file)
    qr, recognition = create_qrcode(
        db,
        merchant_id=target_merchant_id,
        name=name,
        channel=channel,
        amount_mode=amount_mode,
        fixed_amount=fixed_amount,
        content=content,
        remark=remark,
        image_bytes=data,
        content_type=file.content_type or "",
        created_by_user_id=ctx.user.id,
    )
    add_audit(
        db,
        action="qrcode.create",
        actor_user_id=ctx.user.id,
        merchant_id=qr.merchant_id,
        target_type="qrcode",
        target_id=qr.public_id,
        detail=qr.name,
    )
    db.commit()
    merchant = db.get(Merchant, qr.merchant_id)
    return {
        "qrcode": serialize_qrcode(qr, merchant.name if merchant else ""),
        "recognition": recognition,
    }


@router.patch("/{qr_id}")
def edit_qrcode(
    qr_id: int,
    payload: dict,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    _require_manage(ctx)
    qr = _qr_for_scope(db, ctx, qr_id)
    fixed_amount = payload.get("fixed_amount")
    if fixed_amount is not None:
        if isinstance(fixed_amount, bool) or not isinstance(fixed_amount, int) or fixed_amount <= 0:
            raise bad_request("固定金额必须使用大于零的整数分")
    update_qrcode(db, qr, payload, fixed_amount=fixed_amount)
    add_audit(
        db,
        action="qrcode.update",
        actor_user_id=ctx.user.id,
        merchant_id=qr.merchant_id,
        target_type="qrcode",
        target_id=qr.public_id,
        detail=qr.name,
    )
    db.commit()
    merchant = db.get(Merchant, qr.merchant_id)
    return {"qrcode": serialize_qrcode(qr, merchant.name if merchant else "")}


@router.post("/{qr_id}/image")
def change_qrcode_image(
    qr_id: int,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    _require_manage(ctx)
    qr = _qr_for_scope(db, ctx, qr_id)
    data = _read_upload(file)
    recognition = replace_qrcode_image(db, qr, data, file.content_type or "")
    add_audit(
        db,
        action="qrcode.replace_image",
        actor_user_id=ctx.user.id,
        merchant_id=qr.merchant_id,
        target_type="qrcode",
        target_id=qr.public_id,
        detail=qr.name,
    )
    db.commit()
    merchant = db.get(Merchant, qr.merchant_id)
    return {"qrcode": serialize_qrcode(qr, merchant.name if merchant else ""), "recognition": recognition}


@router.post("/{qr_id}/recognize")
def rerun_recognition(
    qr_id: int,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    _require_manage(ctx)
    qr = _qr_for_scope(db, ctx, qr_id)
    recognition = recognize_qrcode(db, qr)
    add_audit(
        db,
        action="qrcode.recognize",
        actor_user_id=ctx.user.id,
        merchant_id=qr.merchant_id,
        target_type="qrcode",
        target_id=qr.public_id,
        detail=qr.name,
    )
    db.commit()
    merchant = db.get(Merchant, qr.merchant_id)
    return {"qrcode": serialize_qrcode(qr, merchant.name if merchant else ""), "recognition": recognition}


@router.get("/{qr_id}/image")
def qrcode_image(
    qr_id: int,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    _require_read(ctx)
    qr = _qr_for_scope(db, ctx, qr_id)
    return Response(
        content=qr.image_data,
        media_type=qr.image_mime,
        headers={
            "Cache-Control": "private, max-age=300",
            "Content-Disposition": f'inline; filename="{qr.public_id}.png"',
        },
    )


@router.delete("/{qr_id}")
def delete_qrcode(
    qr_id: int,
    ctx: AuthContext = Depends(csrf_auth),
    db: Session = Depends(get_db),
):
    _require_manage(ctx)
    qr = _qr_for_scope(db, ctx, qr_id)
    merchant_id = qr.merchant_id
    public_id = qr.public_id
    name = qr.name
    db.delete(qr)
    add_audit(
        db,
        action="qrcode.delete",
        actor_user_id=ctx.user.id,
        merchant_id=merchant_id,
        target_type="qrcode",
        target_id=public_id,
        detail=name,
    )
    db.commit()
    return {"ok": True}
