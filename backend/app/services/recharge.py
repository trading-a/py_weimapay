from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import bad_request, conflict
from app.core.timeutil import iso_utc
from app.models import AppPublication, Merchant, MerchantApp, RechargeSettings

DEFAULT_PRESET_AMOUNTS = [5000, 10000, 50000, 100000]
DEFAULT_MIN_AMOUNT = 100
DEFAULT_MAX_AMOUNT = 1_000_000
MAX_AMOUNT = 1_000_000
PRESET_LIMIT = 20


def get_settings(db: Session) -> RechargeSettings | None:
    return db.scalar(select(RechargeSettings).order_by(RechargeSettings.id).limit(1))


def preset_amounts(settings: RechargeSettings | None) -> list[int]:
    if settings is None:
        return list(DEFAULT_PRESET_AMOUNTS)
    try:
        values = json.loads(settings.preset_amounts or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(values, list):
        return []
    return [int(value) for value in values if isinstance(value, int) and not isinstance(value, bool)]


def _publication_channels(db: Session, app_id: int | None) -> list[dict]:
    if app_id is None:
        return []
    publication = db.get(AppPublication, app_id)
    if publication is None:
        return []
    try:
        snap = json.loads(publication.snapshot)
    except (TypeError, ValueError):
        return []
    channels = snap.get("channels", [])
    return [
        {
            "code": channel.get("code"),
            "display_name": channel.get("display_name"),
            "channel_type": channel.get("channel_type"),
        }
        for channel in channels
        if int(channel.get("channel_type") or 0) in {1, 2, 4}
    ]


def availability(
    db: Session,
    settings: RechargeSettings | None,
    *,
    target_merchant_id: int | None = None,
) -> tuple[bool, str]:
    if settings is None:
        return False, "充值功能未配置"
    if not settings.enabled:
        return False, "充值功能暂未开放"
    if (
        target_merchant_id is not None
        and settings.collector_merchant_id == target_merchant_id
    ):
        return False, "平台充值收款商户不能充值"
    if not settings.collector_merchant_id:
        return False, "充值收款商户未设置"
    merchant = db.get(Merchant, settings.collector_merchant_id)
    if merchant is None:
        return False, "充值收款商户不存在"
    if merchant.status != "active":
        return False, "充值收款商户不可用"
    if not settings.collector_app_id:
        return False, "充值收款应用未设置"
    app = db.get(MerchantApp, settings.collector_app_id)
    if app is None or app.merchant_id != merchant.id:
        return False, "充值收款应用不存在"
    if app.status != "active":
        return False, "充值收款应用不可用"
    if not _publication_channels(db, app.id):
        return False, "充值收款应用未配置收款方式"
    return True, ""


def validate_collector(db: Session, merchant_id: int, app_id: int) -> tuple[Merchant, MerchantApp]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise bad_request("收款商户不存在")
    if merchant.status != "active":
        raise bad_request("收款商户未启用")
    app = db.get(MerchantApp, app_id)
    if app is None or app.merchant_id != merchant.id:
        raise bad_request("收款应用不存在或不属于该商户")
    if app.status != "active":
        raise bad_request("收款应用未启用")
    return merchant, app


def _clean_int(value, label: str, *, min_value: int, max_value: int) -> int:
    if isinstance(value, bool):
        raise bad_request(f"{label}必须是整数")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise bad_request(f"{label}必须是整数") from exc
    if number < min_value or number > max_value:
        raise bad_request(f"{label}超出范围")
    return number


def validate_settings_payload(payload: dict) -> dict:
    merchant_id = _clean_int(payload.get("collector_merchant_id"), "收款商户", min_value=1, max_value=2_147_483_647)
    app_id = _clean_int(payload.get("collector_app_id"), "收款应用", min_value=1, max_value=2_147_483_647)
    raw_presets = payload.get("preset_amounts")
    if not isinstance(raw_presets, list):
        raise bad_request("预设金额必须是列表")
    if len(raw_presets) > PRESET_LIMIT:
        raise bad_request(f"预设金额最多 {PRESET_LIMIT} 个")
    presets: list[int] = []
    for item in raw_presets:
        amount = _clean_int(item, "预设金额", min_value=100, max_value=MAX_AMOUNT)
        if amount % 100 != 0:
            raise bad_request("预设金额必须为整数元")
        if amount in presets:
            raise bad_request("预设金额不能重复")
        presets.append(amount)
    custom_enabled = bool(payload.get("custom_amount_enabled"))
    min_amount = _clean_int(payload.get("min_amount"), "最小金额", min_value=100, max_value=MAX_AMOUNT)
    max_amount = _clean_int(payload.get("max_amount"), "最大金额", min_value=100, max_value=MAX_AMOUNT)
    if min_amount % 100 != 0 or max_amount % 100 != 0:
        raise bad_request("自定义金额上下限必须为整数元")
    if min_amount > max_amount:
        raise bad_request("最小金额不能大于最大金额")
    if not custom_enabled and not presets:
        raise bad_request("关闭自定义金额时至少保留一个预设金额")
    if any(amount < min_amount or amount > max_amount for amount in presets):
        raise bad_request("预设金额必须在自定义金额上下限内")
    return {
        "enabled": bool(payload.get("enabled")),
        "collector_merchant_id": merchant_id,
        "collector_app_id": app_id,
        "preset_amounts": presets,
        "custom_amount_enabled": custom_enabled,
        "min_amount": min_amount,
        "max_amount": max_amount,
    }


def validate_amount(settings: RechargeSettings | None, amount: int) -> int:
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise bad_request("充值金额不正确")
    if amount > MAX_AMOUNT:
        raise bad_request("充值金额超出单笔限制")
    if amount % 100 != 0:
        raise bad_request("充值金额必须为整数元")
    presets = preset_amounts(settings)
    if amount in presets:
        return amount
    if settings is None or not settings.custom_amount_enabled:
        raise bad_request("请选择预设充值金额")
    if amount < int(settings.min_amount or DEFAULT_MIN_AMOUNT) or amount > int(
        settings.max_amount or DEFAULT_MAX_AMOUNT
    ):
        raise bad_request(
            f"充值金额需在 {int(settings.min_amount or DEFAULT_MIN_AMOUNT) // 100} "
            f"到 {int(settings.max_amount or DEFAULT_MAX_AMOUNT) // 100} 元之间"
        )
    return amount


def serialize_settings(db: Session, settings: RechargeSettings | None) -> dict:
    available, reason = availability(db, settings)
    merchant = db.get(Merchant, settings.collector_merchant_id) if settings and settings.collector_merchant_id else None
    app = db.get(MerchantApp, settings.collector_app_id) if settings and settings.collector_app_id else None
    presets = preset_amounts(settings) if settings is not None else []
    return {
        "configured": settings is not None and settings.collector_merchant_id is not None and settings.collector_app_id is not None,
        "enabled": bool(settings.enabled) if settings else False,
        "available": available,
        "unavailable_reason": reason,
        "collector_merchant_id": merchant.id if merchant else None,
        "collector_merchant_name": merchant.name if merchant else "",
        "collector_merchant_status": merchant.status if merchant else "",
        "collector_app_id": app.id if app else None,
        "collector_app_name": app.name if app else "",
        "collector_app_status": app.status if app else "",
        "preset_amounts": presets,
        "custom_amount_enabled": bool(settings.custom_amount_enabled) if settings else True,
        "min_amount": int(settings.min_amount) if settings else DEFAULT_MIN_AMOUNT,
        "max_amount": int(settings.max_amount) if settings else DEFAULT_MAX_AMOUNT,
        "channels": _publication_channels(db, app.id if app else None),
        "updated_by_name": settings.updated_by_name if settings else "",
        "updated_at": iso_utc(settings.updated_at) if settings else None,
    }


def apply_settings_payload(
    settings: RechargeSettings,
    values: dict,
    *,
    admin_id: int | None,
    admin_name: str,
) -> RechargeSettings:
    settings.enabled = values["enabled"]
    settings.collector_merchant_id = values["collector_merchant_id"]
    settings.collector_app_id = values["collector_app_id"]
    settings.preset_amounts = json.dumps(values["preset_amounts"])
    settings.custom_amount_enabled = values["custom_amount_enabled"]
    settings.min_amount = values["min_amount"]
    settings.max_amount = values["max_amount"]
    settings.updated_by_admin_id = admin_id
    settings.updated_by_name = (admin_name or "")[:80]
    return settings
