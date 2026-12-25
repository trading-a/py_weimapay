from __future__ import annotations

import hashlib
import hmac
import json
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_secret
from app.core.db import get_db
from app.core.errors import AppError
from app.models import AppPublication
from app.services.payments import (
    assert_payable,
    create_payment,
    create_scan_payment,
    get_publication_by_mid,
    has_personal_qr_channel,
    payment_fields,
    signed_return_url,
    money_from_decimal,
    pay_url,
    payment_by_order_no,
    payment_by_public_id,
    snapshot_of,
)

router = APIRouter()


def interface_error(message: str, code: int = -1) -> JSONResponse:
    return JSONResponse({"code": code, "msg": message})


async def _read_params(request: Request) -> dict[str, str]:
    pairs: list[tuple[str, str]] = list(request.query_params.multi_items())
    content_type = request.headers.get("content-type", "")
    if request.method == "POST" and (
        content_type.startswith("application/x-www-form-urlencoded")
        or content_type.startswith("multipart/form-data")
    ):
        form = await request.form()
        for key, value in form.multi_items():
            if isinstance(value, str):
                pairs.append((key, value))
    counts: dict[str, int] = {}
    result: dict[str, str] = {}
    for key, value in pairs:
        counts[key] = counts.get(key, 0) + 1
        result[key] = value
    duplicates = [key for key, count in counts.items() if count > 1]
    if duplicates:
        raise ValueError("重复的请求参数：" + ", ".join(duplicates))
    return result


def _md5_signature(raw: str) -> str:
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _query_allowed(request: Request, publication: AppPublication, snap: dict) -> bool:
    allowed = list(snap.get("allowed_query_ips") or [])
    host = (request.client.host if request.client else "") or ""
    if allowed:
        return host in allowed
    return not get_settings().production


def _get_order_payment(db: Session, params: dict[str, str]) -> tuple[object, AppPublication, dict]:
    order_id = params.get("orderId", "")
    if not order_id:
        raise AppError(404, "NOT_FOUND", "请提供云端订单号")
    try:
        payment = payment_by_order_no(db, order_id)
    except AppError as exc:
        raise AppError(404, "NOT_FOUND", "云端订单编号不存在") from exc
    publication = db.get(AppPublication, payment.app_id)
    if publication is None:
        raise AppError(404, "NOT_FOUND", "订单配置不存在")
    return payment, publication, snapshot_of(publication)


@router.api_route("/createOrder", methods=["GET", "POST"])
async def create_order(request: Request, db: Session = Depends(get_db)):
    try:
        params = await _read_params(request)
    except ValueError as exc:
        return interface_error(str(exc))
    mid = (params.get("mid") or "").strip()
    pay_id = params.get("payId") or ""
    param = params.get("param") or ""
    type_text = params.get("type") or ""
    price_text = params.get("price") or ""
    supplied = (params.get("sign") or "").lower()
    if not mid or not pay_id:
        return interface_error("请传入商户号和商户订单号")
    if not supplied:
        return interface_error("请传入签名")
    publication = get_publication_by_mid(db, mid)
    if publication is None or publication.app_status != "active":
        return interface_error("商户不存在或商户状态异常！", -6)
    snap = snapshot_of(publication)
    key = decrypt_secret(snap.get("key_enc"))
    expected = _md5_signature(mid + pay_id + param + type_text + price_text + key)
    if not hmac.compare_digest(supplied, expected):
        return interface_error("签名错误")
    try:
        channel_type = int(type_text)
    except ValueError:
        return interface_error("支付方式错误")
    if channel_type not in {1, 2, 4}:
        return interface_error("支付方式错误")
    try:
        amount = money_from_decimal(price_text)
    except AppError as exc:
        return interface_error(exc.message)
    try:
        assert_payable(publication)
        order_kwargs = {
            "merchant_order_no": pay_id,
            "amount": amount,
            "currency": "CNY",
            "description": param[:200],
            "channel_type": channel_type,
            "param": param,
            "notify_url": params.get("notifyUrl") or "",
            "return_url": params.get("returnUrl") or "",
            "expires_in": int(snap.get("timeout_minutes", 5)) * 60,
        }
        if has_personal_qr_channel(publication, channel_type):
            payment, _attempt = create_scan_payment(db, publication, **order_kwargs)
        else:
            payment = create_payment(db, publication, **order_kwargs)
        db.commit()
    except AppError as exc:
        db.rollback()
        if exc.code == "ORDER_NO_EXISTS":
            return interface_error("商户订单号已存在")
        return interface_error(exc.message)
    except Exception:
        db.rollback()
        raise
    if params.get("isHtml") == "1":
        return RedirectResponse(url=pay_url(payment), status_code=302)
    return JSONResponse({"code": 1, "msg": "成功", "data": payment_fields(payment, publication)})


@router.api_route("/pay/getOrder", methods=["GET", "POST"])
@router.api_route("/getOrder", methods=["GET", "POST"])
async def get_order(request: Request, db: Session = Depends(get_db)):
    try:
        params = await _read_params(request)
        payment, publication, snap = _get_order_payment(db, params)
    except ValueError as exc:
        return interface_error(str(exc))
    except AppError as exc:
        return interface_error(exc.message)
    if not _query_allowed(request, publication, snap):
        return interface_error("来源地址未授权")
    return JSONResponse({"code": 1, "msg": "成功", "data": payment_fields(payment, publication)})


@router.api_route("/pay/checkOrder", methods=["GET", "POST"])
@router.api_route("/checkOrder", methods=["GET", "POST"])
async def check_order(request: Request, db: Session = Depends(get_db)):
    try:
        params = await _read_params(request)
        payment, publication, snap = _get_order_payment(db, params)
    except ValueError as exc:
        return interface_error(str(exc))
    except AppError as exc:
        return interface_error(exc.message)
    if not _query_allowed(request, publication, snap):
        return interface_error("来源地址未授权")
    if payment.status != "succeeded":
        if payment.status in {"failed", "canceled", "expired"}:
            return interface_error("订单已过期")
        return interface_error("订单未支付")
    key = decrypt_secret(snap.get("key_enc"))
    return JSONResponse(
        {
            "code": 1,
            "msg": "成功",
            "data": signed_return_url(payment, publication, key),
        }
    )


@router.get("/pay/payinfo")
def pay_info(orderId: str, db: Session = Depends(get_db)):  # noqa: N803 - protocol query name
    try:
        payment = payment_by_order_no(db, orderId)
    except AppError:
        return PlainTextResponse("订单编号不存在", status_code=404)
    return RedirectResponse(url=pay_url(payment), status_code=302)


@router.get("/getpayurl")
def get_pay_url() -> PlainTextResponse:
    return PlainTextResponse(urlsplit(get_settings().gateway_public_url).netloc)
