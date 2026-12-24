from __future__ import annotations

import hashlib
import io

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import new_token
from app.core.errors import bad_request, not_found
from app.core.timeutil import iso_utc
from app.models import ChannelAccount, Merchant, MerchantApp, QrCode
from app.services.ocr_client import recognize_image

ALLOWED_IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp"}
MAX_SIDE = 4096
MAX_PIXELS = 16_000_000


def normalize_image(data: bytes, content_type: str = "") -> tuple[bytes, str, int, str]:
    if content_type and content_type.lower() not in ALLOWED_IMAGE_MIMES:
        raise bad_request("二维码图片仅支持 PNG、JPEG 或 WebP")
    if not data:
        raise bad_request("请选择二维码图片")
    if len(data) > get_settings().qrcode_max_bytes:
        raise bad_request("二维码图片不能超过 2MB")
    try:
        Image.open(io.BytesIO(data)).verify()
        image = Image.open(io.BytesIO(data))
        width, height = image.size
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise bad_request("文件不是有效的图片") from exc
    if width > MAX_SIDE or height > MAX_SIDE or width * height > MAX_PIXELS:
        raise bad_request("二维码图片尺寸过大，最大支持 4096×4096 且不超过 1600 万像素")
    try:
        image = ImageOps.exif_transpose(image)
        if getattr(image, "is_animated", False):
            image.seek(0)
        if image.mode not in {"RGB", "RGBA"}:
            image = image.convert("RGBA" if "transparency" in image.info else "RGB")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        normalized = buffer.getvalue()
    except Exception as exc:  # noqa: BLE001
        raise bad_request("无法处理该图片，请更换二维码图片") from exc
    if len(normalized) > get_settings().qrcode_max_bytes:
        raise bad_request("处理后的二维码图片超过 2MB")
    return normalized, "image/png", len(normalized), hashlib.sha256(normalized).hexdigest()


def _validate_channel(db: Session, code: str) -> ChannelAccount:
    channel = db.scalar(select(ChannelAccount).where(ChannelAccount.code == code))
    if channel is None:
        raise bad_request("二维码支付渠道不存在")
    return channel


def _recognize_and_apply(qr: QrCode) -> dict:
    result = recognize_image(qr.image_data, f"{qr.public_id}.png")
    qr.decoded_text = result.get("decoded_text", "")[:4000]
    qr.ocr_text = result.get("ocr_text", "")[:8000]
    if not qr.content and qr.decoded_text:
        qr.content = qr.decoded_text[:4000]
    return result


def create_qrcode(
    db: Session,
    *,
    merchant_id: int,
    app_id: int,
    name: str,
    channel: str,
    amount_mode: str,
    fixed_amount: int | None,
    content: str,
    remark: str,
    image_bytes: bytes,
    content_type: str,
    created_by_user_id: int | None,
) -> tuple[QrCode, dict]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise not_found("商户不存在")
    app = db.get(MerchantApp, app_id)
    if app is None or app.merchant_id != merchant_id:
        raise bad_request("所属应用不存在")
    if app.status != "active":
        raise bad_request("所属应用已停用")
    name = (name or "").strip()
    if not name or len(name) > 100:
        raise bad_request("二维码名称不能为空且不能超过 100 个字符")
    _validate_channel(db, channel)
    if amount_mode not in {"any", "fixed"}:
        raise bad_request("二维码金额模式不正确")
    if amount_mode == "fixed" and (fixed_amount is None or fixed_amount <= 0):
        raise bad_request("固定金额二维码必须填写大于零的金额")
    if amount_mode == "any":
        fixed_amount = None
    normalized, mime, size, digest = normalize_image(image_bytes, content_type)
    now = None
    qr = QrCode(
        public_id=new_token("qr_", 12),
        merchant_id=merchant_id,
        app_id=app_id,
        name=name,
        channel=channel,
        amount_mode=amount_mode,
        fixed_amount=fixed_amount,
        content=(content or "").strip()[:4000],
        decoded_text="",
        ocr_text="",
        image_data=normalized,
        image_mime=mime,
        image_size=size,
        image_sha256=digest,
        status="active",
        remark=(remark or "")[:300],
        created_by_user_id=created_by_user_id,
    )
    db.add(qr)
    db.flush()
    recognition = _recognize_and_apply(qr)
    db.flush()
    return qr, recognition


def update_qrcode(
    db: Session,
    qr: QrCode,
    payload: dict,
    *,
    fixed_amount: int | None = None,
) -> QrCode:
    if "name" in payload:
        name = str(payload.get("name") or "").strip()
        if not name or len(name) > 100:
            raise bad_request("二维码名称不能为空且不能超过 100 个字符")
        qr.name = name
    if "channel" in payload:
        _validate_channel(db, str(payload.get("channel") or ""))
        qr.channel = str(payload["channel"])
    if "amount_mode" in payload:
        mode = str(payload.get("amount_mode") or "")
        if mode not in {"any", "fixed"}:
            raise bad_request("二维码金额模式不正确")
        qr.amount_mode = mode
    if qr.amount_mode == "any":
        qr.fixed_amount = None
    elif "fixed_amount" in payload or fixed_amount is not None:
        if fixed_amount is None or fixed_amount <= 0:
            raise bad_request("固定金额二维码必须填写大于零的金额")
        qr.fixed_amount = fixed_amount
    if qr.amount_mode == "fixed" and (qr.fixed_amount is None or qr.fixed_amount <= 0):
        raise bad_request("固定金额二维码必须填写大于零的金额")
    if "content" in payload:
        qr.content = str(payload.get("content") or "").strip()[:4000]
    if "remark" in payload:
        qr.remark = str(payload.get("remark") or "")[:300]
    if "status" in payload:
        status = str(payload.get("status") or "")
        if status not in {"active", "disabled"}:
            raise bad_request("二维码状态不正确")
        qr.status = status
    return qr


def replace_qrcode_image(
    db: Session, qr: QrCode, image_bytes: bytes, content_type: str
) -> dict:
    normalized, mime, size, digest = normalize_image(image_bytes, content_type)
    qr.image_data = normalized
    qr.image_mime = mime
    qr.image_size = size
    qr.image_sha256 = digest
    qr.decoded_text = ""
    qr.ocr_text = ""
    recognition = _recognize_and_apply(qr)
    db.flush()
    return recognition


def recognize_qrcode(db: Session, qr: QrCode) -> dict:
    result = _recognize_and_apply(qr)
    db.flush()
    return result


def serialize_qrcode(
    qr: QrCode,
    merchant_name: str = "",
    app: MerchantApp | None = None,
) -> dict:
    app_name = app.name if app is not None else "未知应用"
    return {
        "id": qr.id,
        "qr_id": qr.public_id,
        "merchant_id": qr.merchant_id,
        "merchant_name": merchant_name,
        "app_public_id": app.public_id if app is not None else None,
        "app_name": app_name,
        "name": qr.name,
        "channel": qr.channel,
        "amount_mode": qr.amount_mode,
        "fixed_amount": qr.fixed_amount,
        "content": qr.content,
        "decoded_text": qr.decoded_text,
        "ocr_text": qr.ocr_text,
        "remark": qr.remark,
        "status": qr.status,
        "image_mime": qr.image_mime,
        "image_size": qr.image_size,
        "image_sha256": qr.image_sha256,
        "image_url": f"/api/console/qrcodes/{qr.id}/image?v={qr.image_sha256[:10]}",
        "created_at": iso_utc(qr.created_at),
        "updated_at": iso_utc(qr.updated_at),
    }
