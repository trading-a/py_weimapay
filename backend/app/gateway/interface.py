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
    start_attempt,
)

router = APIRouter()


def interface_error(message: str, code: int = -1) -> JSONResponse:
    return JSONResponse({"code": code, "msg": message})


def _json_object_without_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("重复的请求参数：" + key)
        result[key] = value
    return result


async def _read_params(request: Request) -> dict[str, str]:
    pairs: list[tuple[str, str]] = list(request.query_params.multi_items())
    content_type = request.headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    if request.method == "POST":
        if media_type in {"application/x-www-form-urlencoded", "multipart/form-data"}:
            form = await request.form()
            for key, value in form.multi_items():
                if isinstance(value, str):
                    pairs.append((key, value))
        elif media_type == "application/json" or media_type.endswith("+json"):
            raw = await request.body()
            if raw.strip():
                try:
                    data = json.loads(
                        raw.decode("utf-8"),
                        object_pairs_hook=_json_object_without_duplicates,
                    )
                except UnicodeDecodeError as exc:
                    raise ValueError("JSON 请求体必须使用 UTF-8 编码") from exc
                except json.JSONDecodeError as exc:
                    raise ValueError("请求体不是有效的 JSON") from exc
                if not isinstance(data, dict):
                    raise ValueError("JSON 请求体必须是对象")
                for key, value in data.items():
                    if not isinstance(value, str):
                        raise ValueError("JSON 请求参数必须全部为字符串：" + key)
                    pairs.append((key, value))
        else:
            raw = await request.body()
            if raw.strip():
                raise ValueError("请求体只支持表单或 JSON")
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


@router.api_route("/pay/createOrder", methods=["GET", "POST"])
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
            start_attempt(db, payment, publication, channel_type=channel_type)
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
    data = payment_fields(payment, publication)
    data["returnUrl"] = ""
    if payment.status == "succeeded":
        key = decrypt_secret(snap.get("key_enc"))
        data["returnUrl"] = signed_return_url(payment, publication, key)
    return JSONResponse({"code": 1, "msg": "成功", "data": data})


@router.get("/pay/payInfo")
def pay_info(orderId: str, db: Session = Depends(get_db)):  # noqa: N803 - protocol query name
    try:
        payment = payment_by_order_no(db, orderId)
    except AppError:
        return PlainTextResponse("订单编号不存在", status_code=404)
    return RedirectResponse(url=pay_url(payment), status_code=302)


@router.get("/pay/getPayUrl")
def get_pay_url() -> PlainTextResponse:
    return PlainTextResponse(urlsplit(get_settings().gateway_public_url).netloc)
