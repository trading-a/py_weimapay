from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import bad_request, conflict, forbidden, not_found
from app.core.timeutil import iso_utc
from app.models import SystemConfig

_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_.:-]{1,99}$")
_VALUE_TYPES = ("string", "int", "bool", "json")
_TRUE_VALUES = {"true", "1"}
_FALSE_VALUES = {"false", "0"}

MERCHANT_REGISTRATION_KEY = "merchant.registration.enabled"
APP_CREATION_KEY = "app.creation.enabled"
WALLET_INITIAL_GIFT_KEY = "wallet.initial_gift_amount"
COMMISSION_DEFAULT_RATE_KEY = "commission.default_rate"

BUILTIN_CONFIGS: tuple[dict[str, str], ...] = (
    {
        "name": "允许注册新商户",
        "config_key": MERCHANT_REGISTRATION_KEY,
        "config_value": "true",
        "config_group": "platform",
        "value_type": "bool",
        "remark": "关闭后不能注册新商户或新建商户工作空间；纯账号注册和已有商户不受影响",
    },
    {
        "name": "允许创建新应用",
        "config_key": APP_CREATION_KEY,
        "config_value": "true",
        "config_group": "platform",
        "value_type": "bool",
        "remark": "关闭后商户不能自主新建应用；已有应用和审核自动创建的默认应用不受影响",
    },
    {
        "name": "新商户初始赠送金额",
        "config_key": WALLET_INITIAL_GIFT_KEY,
        "config_value": "10.00",
        "config_group": "wallet",
        "value_type": "string",
        "remark": "单位元；新商户首次审核通过时发放一次，0 表示不发放",
    },
    {
        "name": "默认平台佣金费率",
        "config_key": COMMISSION_DEFAULT_RATE_KEY,
        "config_value": "0.02",
        "config_group": "commission",
        "value_type": "string",
        "remark": "比例格式，0.02 表示 2%；仅用于新创建商户，已有商户不随此参数变化",
    },
)


def serialize_config(config: SystemConfig) -> dict[str, Any]:
    return {
        "id": config.id,
        "name": config.name,
        "config_key": config.config_key,
        "config_value": config.config_value,
        "config_group": config.config_group,
        "value_type": config.value_type,
        "is_builtin": config.is_builtin,
        "remark": config.remark,
        "created_at": iso_utc(config.created_at),
        "updated_at": iso_utc(config.updated_at),
    }


def get_config_or_404(db: Session, config_id: int) -> SystemConfig:
    config = db.get(SystemConfig, config_id)
    if config is None:
        raise not_found("参数不存在")
    return config


def _normalize_key(value: Any) -> str:
    key = str(value or "").strip().lower()
    if not _KEY_PATTERN.fullmatch(key):
        raise bad_request("参数键需以小写字母开头，仅包含小写字母、数字、_.:-")
    return key


def _clean_name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise bad_request("参数名称不能为空")
    name = value.strip()
    if len(name) > 100:
        raise bad_request("参数名称不能超过 100 个字符")
    return name


def _clean_group(value: Any) -> str:
    if value is None:
        return "default"
    if not isinstance(value, str):
        raise bad_request("参数分组格式不正确")
    group = value.strip() or "default"
    if len(group) > 50:
        raise bad_request("参数分组不能超过 50 个字符")
    return group


def _clean_remark(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise bad_request("备注格式不正确")
    remark = value.strip()
    if len(remark) > 255:
        raise bad_request("备注不能超过 255 个字符")
    return remark or None


def _validate_value_type(value_type: str) -> str:
    if value_type not in _VALUE_TYPES:
        raise bad_request(f"参数类型必须是: {', '.join(_VALUE_TYPES)}")
    return value_type


def _clean_value(value: Any) -> str | None:
    if value is not None and not isinstance(value, str):
        raise bad_request("参数值必须是文本")
    return value


def _validate_value(value_type: str, value: str | None) -> None:
    if value is None or value_type == "string":
        return
    text = value.strip()
    try:
        if value_type == "int":
            int(text)
        elif value_type == "bool":
            if text.lower() not in _TRUE_VALUES | _FALSE_VALUES:
                raise ValueError
        elif value_type == "json":
            json.loads(text)
        else:
            raise ValueError
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise bad_request(f"参数值不符合 {value_type} 类型") from exc


def _validate_business_value(key: str, value: str | None) -> None:
    if value is None:
        return
    if key == WALLET_INITIAL_GIFT_KEY:
        try:
            amount = Decimal(value.strip())
            if amount < 0 or amount > Decimal("100000") or amount.as_tuple().exponent < -2:
                raise ValueError
        except (InvalidOperation, ValueError) as exc:
            raise bad_request("初始赠送金额必须在 0 到 100000 元之间，最多 2 位小数") from exc
    elif key == COMMISSION_DEFAULT_RATE_KEY:
        try:
            rate = Decimal(value.strip())
            if rate < 0 or rate > Decimal("0.5") or rate.as_tuple().exponent < -4:
                raise ValueError
        except (InvalidOperation, ValueError) as exc:
            raise bad_request("默认佣金费率必须在 0 到 0.5 之间，最多 4 位小数") from exc


def list_configs(
    db: Session,
    page: int,
    page_size: int,
    keyword: str | None = None,
    config_group: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(SystemConfig)
    if keyword and keyword.strip():
        term = f"%{keyword.strip()}%"
        stmt = stmt.where(
            or_(
                SystemConfig.name.ilike(term),
                SystemConfig.config_key.ilike(term.lower()),
            )
        )
    if config_group and config_group.strip():
        stmt = stmt.where(SystemConfig.config_group == config_group.strip())
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(SystemConfig.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return [serialize_config(row) for row in rows], total


def create_config(db: Session, payload: dict[str, Any]) -> SystemConfig:
    name = _clean_name(payload.get("name"))
    key = _normalize_key(payload.get("config_key"))
    value_type = _validate_value_type(str(payload.get("value_type") or "string"))
    value = _clean_value(payload.get("config_value"))
    _validate_value(value_type, value)
    _validate_business_value(key, value)
    if db.scalar(select(SystemConfig.id).where(SystemConfig.config_key == key)) is not None:
        raise conflict("参数键已存在")
    config = SystemConfig(
        name=name,
        config_key=key,
        config_value=value,
        config_group=_clean_group(payload.get("config_group")),
        value_type=value_type,
        is_builtin=False,
        remark=_clean_remark(payload.get("remark")),
    )
    db.add(config)
    db.flush()
    return config


def update_config(
    db: Session, config_id: int, payload: dict[str, Any]
) -> tuple[SystemConfig, dict[str, tuple[Any, Any]]]:
    config = get_config_or_404(db, config_id)
    changes: dict[str, tuple[Any, Any]] = {}

    if "name" in payload:
        name = _clean_name(payload.get("name"))
        if name != config.name:
            changes["name"] = (config.name, name)
            config.name = name
    if "config_key" in payload:
        key = _normalize_key(payload.get("config_key"))
        if key != config.config_key:
            if config.is_builtin:
                raise bad_request("内置参数键不能修改")
            exists = db.scalar(
                select(SystemConfig.id).where(
                    SystemConfig.config_key == key,
                    SystemConfig.id != config.id,
                )
            )
            if exists is not None:
                raise conflict("参数键已存在")
            changes["config_key"] = (config.config_key, key)
            config.config_key = key
    if "value_type" in payload:
        value_type = _validate_value_type(str(payload.get("value_type")))
        if value_type != config.value_type:
            if config.is_builtin:
                raise bad_request("内置参数值类型不能修改")
            changes["value_type"] = (config.value_type, value_type)
            config.value_type = value_type
    if "config_group" in payload:
        group = _clean_group(payload.get("config_group"))
        if group != config.config_group:
            changes["config_group"] = (config.config_group, group)
            config.config_group = group
    if "remark" in payload:
        remark = _clean_remark(payload.get("remark"))
        if remark != config.remark:
            changes["remark"] = (config.remark, remark)
            config.remark = remark
    if "config_value" in payload:
        value = _clean_value(payload.get("config_value"))
        if value != config.config_value:
            changes["config_value"] = (config.config_value, value)
            config.config_value = value

    _validate_value(config.value_type, config.config_value)
    _validate_business_value(config.config_key, config.config_value)
    db.flush()
    return config, changes


def delete_config(db: Session, config_id: int) -> SystemConfig:
    config = get_config_or_404(db, config_id)
    if config.is_builtin:
        raise bad_request("内置参数不能删除")
    db.delete(config)
    db.flush()
    return config


def get_bool_config(db: Session, key: str, default: bool = True) -> bool:
    raw = db.scalar(select(SystemConfig.config_value).where(SystemConfig.config_key == key))
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in _TRUE_VALUES:
        return True
    if value in _FALSE_VALUES:
        return False
    return default


def commission_default_rate_bps(db: Session) -> int:
    raw = db.scalar(
        select(SystemConfig.config_value).where(
            SystemConfig.config_key == COMMISSION_DEFAULT_RATE_KEY
        )
    )
    try:
        rate = Decimal((raw if raw is not None else "0.02").strip())
        if not rate.is_finite() or rate < 0 or rate > Decimal("0.5"):
            return 200
    except (InvalidOperation, AttributeError):
        return 200
    return int((rate * Decimal(10000)).to_integral_value())


def initial_gift_amount_cents(db: Session) -> int:
    raw = db.scalar(
        select(SystemConfig.config_value).where(
            SystemConfig.config_key == WALLET_INITIAL_GIFT_KEY
        )
    )
    try:
        amount = Decimal((raw if raw is not None else "10.00").strip())
        if not amount.is_finite() or amount < 0 or amount > Decimal("100000"):
            return 1000
    except (InvalidOperation, AttributeError):
        return 1000
    return int((amount * Decimal(100)).to_integral_value())


def get_platform_features(db: Session) -> dict[str, bool]:
    return {
        "allow_merchant_registration": get_bool_config(db, MERCHANT_REGISTRATION_KEY),
        "allow_app_creation": get_bool_config(db, APP_CREATION_KEY),
    }


def require_merchant_registration(db: Session) -> None:
    if not get_bool_config(db, MERCHANT_REGISTRATION_KEY):
        raise forbidden("平台暂未开放新商户注册", "MERCHANT_REGISTRATION_DISABLED")


def require_app_creation(db: Session) -> None:
    if not get_bool_config(db, APP_CREATION_KEY):
        raise forbidden("平台暂未开放创建新应用", "APP_CREATION_DISABLED")


def seed_builtin_configs(db: Session) -> int:
    for entry in BUILTIN_CONFIGS:
        config = db.scalar(
            select(SystemConfig).where(SystemConfig.config_key == entry["config_key"])
        )
        if config is None:
            db.add(
                SystemConfig(
                    name=entry["name"],
                    config_key=entry["config_key"],
                    config_value=entry["config_value"],
                    config_group=entry["config_group"],
                    value_type=entry["value_type"],
                    is_builtin=True,
                    remark=entry["remark"],
                )
            )
        else:
            config.name = entry["name"]
            config.config_group = entry["config_group"]
            config.value_type = entry["value_type"]
            config.is_builtin = True
            config.remark = entry["remark"]
    db.flush()
    return len(BUILTIN_CONFIGS)
