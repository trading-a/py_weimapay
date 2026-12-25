from __future__ import annotations

import json
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import (
    decrypt_secret,
    encrypt_secret,
    generate_key,
    generate_mid,
    new_token,
)
from app.core.errors import bad_request, conflict, not_found
from app.core.timeutil import iso_utc, now_utc
from app.models import (
    AppPublication,
    ChannelAccount,
    Merchant,
    MerchantApp,
    MerchantMember,
    QrCode,
    User,
)
from app.services.permissions import (
    MERCHANT_ROLE_LABELS,
    MERCHANT_ROLE_PERMISSIONS,
    PLATFORM_ROLE_LABELS,
    permissions_for,
)
from app.services.system_configs import get_platform_features
from app.services.urls import normalize_domains, parse_list, validate_callback_url


DEFAULT_APP_NAME = "默认收款应用"
DEFAULT_APP_FEE_BPS = 38


def get_merchant(db: Session, merchant_id: int) -> Merchant:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise not_found("商户不存在")
    return merchant


def create_merchant(
    db: Session,
    *,
    name: str,
    owner_user_id: int,
    contact_email: str = "",
    contact_name: str = "",
    contact_phone: str = "",
    remark: str = "",
) -> tuple[Merchant, MerchantMember]:
    name = (name or "").strip()
    if not name or len(name) > 100:
        raise bad_request("请输入不超过 100 个字符的商户名称")
    user = db.get(User, owner_user_id)
    if user is None:
        raise not_found("用户不存在")
    merchant = Merchant(
        public_id=new_token("mch_", 10),
        name=name,
        contact_name=(contact_name or user.display_name)[:80],
        contact_email=(contact_email or user.email)[:255],
        contact_phone=(contact_phone or "")[:40],
        remark=(remark or "")[:500],
        status="pending",
        created_by_user_id=owner_user_id,
    )
    db.add(merchant)
    db.flush()
    member = MerchantMember(user_id=owner_user_id, merchant_id=merchant.id, role="owner")
    db.add(member)
    db.flush()
    return merchant, member


def serialize_merchant(merchant: Merchant, *, role: str | None = None) -> dict:
    return {
        "id": merchant.id,
        "public_id": merchant.public_id,
        "name": merchant.name,
        "contact_name": merchant.contact_name,
        "contact_email": merchant.contact_email,
        "contact_phone": merchant.contact_phone,
        "remark": merchant.remark,
        "status": merchant.status,
        "review_reason": merchant.review_reason,
        "approved_at": iso_utc(merchant.approved_at),
        "created_at": iso_utc(merchant.created_at),
        "role": role,
        "role_label": MERCHANT_ROLE_LABELS.get(role or "", ""),
    }


def serialize_me(db: Session, ctx) -> dict:  # noqa: ANN001
    memberships = []
    rows = db.execute(
        select(MerchantMember, Merchant)
        .join(Merchant, Merchant.id == MerchantMember.merchant_id)
        .where(MerchantMember.user_id == ctx.user.id)
        .order_by(Merchant.id)
    ).all()
    for membership, merchant in rows:
        memberships.append(serialize_merchant(merchant, role=membership.role))
    return {
        "user": {
            "id": ctx.user.id,
            "email": ctx.user.email,
            "display_name": ctx.user.display_name,
            "created_at": iso_utc(ctx.user.created_at),
            "last_login_at": iso_utc(ctx.user.last_login_at),
            "platform_role": None,
            "platform_role_label": "",
        },
        "active_scope": {
            "type": ctx.session.active_scope_type,
            "merchant_id": ctx.session.active_merchant_id,
            "merchant": serialize_merchant(ctx.merchant, role=ctx.membership.role)
            if ctx.merchant and ctx.membership
            else None,
        },
        "memberships": memberships,
        "permissions": sorted(ctx.permissions),
        "csrf_token": ctx.session.csrf_token,
        "is_platform": ctx.is_platform,
        "platform_admin_entry": bool(ctx.user.platform_role),
        "features": get_platform_features(db),
    }


def _validation_domains(app: MerchantApp) -> list[str]:
    domains = normalize_domains(app.allowed_domains)
    for value in (app.default_notify_url, app.default_return_url):
        if value:
            host = (urlsplit(value).hostname or "").lower()
            if host and host not in domains:
                domains.append(host)
    return normalize_domains(domains)


def serialize_app(db: Session, app: MerchantApp) -> dict:
    channels = list(
        db.scalars(select(ChannelAccount).order_by(ChannelAccount.sort_order, ChannelAccount.id))
    )
    return {
        "id": app.id,
        "public_id": app.public_id,
        "merchant_id": app.merchant_id,
        "name": app.name,
        "status": app.status,
        "mid": app.mid,
        "key_set": bool(app.key_enc),
        "default_notify_url": app.default_notify_url,
        "default_return_url": app.default_return_url,
        "allowed_domains": normalize_domains(app.allowed_domains),
        "allowed_query_ips": parse_list(app.allowed_query_ips),
        "allowed_channels": parse_list(app.allowed_channels),
        "fee_bps": app.fee_bps,
        "timeout_minutes": app.timeout_minutes,
        "available_channels": [
            {
                "code": c.code,
                "display_name": c.display_name,
                "channel_type": c.channel_type,
                "enabled": c.enabled,
            }
            for c in channels
        ],
        "created_at": iso_utc(app.created_at),
        "updated_at": iso_utc(app.updated_at),
    }


def publish_app(db: Session, app: MerchantApp) -> AppPublication:
    db.flush()
    merchant = get_merchant(db, app.merchant_id)
    channels = list(
        db.scalars(
            select(ChannelAccount)
            .where(ChannelAccount.enabled.is_(True))
            .order_by(ChannelAccount.sort_order, ChannelAccount.id)
        )
    )
    allowed = parse_list(app.allowed_channels)
    selected_channels = [c for c in channels if not allowed or c.code in allowed]
    channel_types = {c.code: c.channel_type for c in selected_channels}
    qrcodes = []
    for qr in db.scalars(
        select(QrCode)
        .where(QrCode.app_id == app.id, QrCode.status == "active")
        .order_by(QrCode.id)
    ):
        content = (qr.content or "").strip() or (qr.decoded_text or "").strip()
        if not content or qr.channel not in channel_types:
            continue
        qrcodes.append(
            {
                "public_id": qr.public_id,
                "name": qr.name,
                "channel": qr.channel,
                "channel_type": channel_types[qr.channel],
                "amount_mode": qr.amount_mode,
                "fixed_amount": qr.fixed_amount,
                "content": content,
            }
        )
    domains = _validation_domains(app)
    snapshot = {
        "v": 1,
        "key_enc": app.key_enc,
        "default_notify_url": app.default_notify_url,
        "default_return_url": app.default_return_url,
        "allowed_domains": domains,
        "allowed_query_ips": parse_list(app.allowed_query_ips),
        "allowed_channels": [c.code for c in selected_channels],
        "fee_bps": app.fee_bps,
        "timeout_minutes": app.timeout_minutes,
        "channels": [
            {
                "code": c.code,
                "display_name": c.display_name,
                "channel_type": c.channel_type,
                "provider": c.provider,
                "enabled": c.enabled,
            }
            for c in selected_channels
        ],
        "qrcodes": qrcodes,
    }
    published = db.get(AppPublication, app.id)
    if published is None:
        published = AppPublication(
            app_id=app.id,
            version=1,
            app_public_id=app.public_id,
            merchant_id=merchant.id,
            merchant_public_id=merchant.public_id,
            merchant_name=merchant.name,
            merchant_status=merchant.status,
            app_name=app.name,
            app_status=app.status,
            mid=app.mid,
            snapshot=json.dumps(snapshot, ensure_ascii=False),
        )
        db.add(published)
    else:
        published.version += 1
        published.app_public_id = app.public_id
        published.merchant_id = merchant.id
        published.merchant_public_id = merchant.public_id
        published.merchant_name = merchant.name
        published.merchant_status = merchant.status
        published.app_name = app.name
        published.app_status = app.status
        published.mid = app.mid
        published.snapshot = json.dumps(snapshot, ensure_ascii=False)
        published.published_at = now_utc()
    db.flush()
    return published


def republish_merchant(db: Session, merchant_id: int) -> None:
    apps = list(db.scalars(select(MerchantApp).where(MerchantApp.merchant_id == merchant_id)))
    for app in apps:
        publish_app(db, app)


def republish_all(db: Session) -> None:
    for app in db.scalars(select(MerchantApp)):
        publish_app(db, app)


def republish_apps(db: Session, app_ids: list[int | None]) -> None:
    for app_id in sorted({item for item in app_ids if item is not None}):
        app = db.get(MerchantApp, app_id)
        if app is not None:
            publish_app(db, app)


def _optional_domain_from_url(url: str, domains: list[str]) -> list[str]:
    host = (urlsplit(url).hostname or "").lower() if url else ""
    if host and host not in domains:
        return domains + [host]
    return domains


def _clean_app_payload(
    db: Session,
    app: MerchantApp,
    payload: dict,
    *,
    creating: bool,
) -> tuple[dict | None, str | None]:
    name = str(payload.get("name", app.name)).strip()
    if not name or len(name) > 100:
        raise bad_request("应用名称不能为空且不能超过 100 个字符")
    status = str(payload.get("status", app.status))
    if status not in {"active", "disabled"}:
        raise bad_request("应用状态不正确")
    domains = normalize_domains(payload.get("allowed_domains", app.allowed_domains))
    notify_url = str(payload.get("default_notify_url", app.default_notify_url) or "").strip()
    return_url = str(payload.get("default_return_url", app.default_return_url) or "").strip()
    domains = _optional_domain_from_url(notify_url, domains)
    domains = _optional_domain_from_url(return_url, domains)
    notify_url = validate_callback_url(notify_url, domains, allow_empty=True)
    return_url = validate_callback_url(return_url, domains, allow_empty=True)
    query_ips = parse_list(payload.get("allowed_query_ips", app.allowed_query_ips))
    channels = parse_list(payload.get("allowed_channels", app.allowed_channels))
    valid_channels = set(db.scalars(select(ChannelAccount.code)))
    unknown = [c for c in channels if c not in valid_channels]
    if unknown:
        raise bad_request("包含不存在的支付渠道：" + ", ".join(unknown))
    try:
        fee_bps = int(payload.get("fee_bps", app.fee_bps))
        timeout = int(payload.get("timeout_minutes", app.timeout_minutes))
    except (TypeError, ValueError) as exc:
        raise bad_request("费率和超时时间必须是整数") from exc
    if fee_bps < 0 or fee_bps > 5000:
        raise bad_request("费率必须在 0 到 5000 基点之间")
    if timeout < 1 or timeout > 1440:
        raise bad_request("支付超时必须在 1 到 1440 分钟之间")
    mid = str(payload.get("mid", app.mid) or "").strip() or None
    if mid and (not mid.isdigit() or len(mid) > 18):
        raise bad_request("商户号必须是数字")
    if mid:
        exists = db.scalar(
            select(MerchantApp).where(
                MerchantApp.mid == mid,
                MerchantApp.id != app.id,
            )
        )
        if exists:
            raise conflict("该商户号已被其他应用使用")
    key = str(payload.get("key") or "").strip()
    is_active = status == "active"
    if creating and not mid:
        mid = generate_mid()
    input_secrets = None
    if creating:
        key = key or generate_key()
        input_secrets = {"key": key}
    elif key:
        input_secrets = {"key": key}
    app.name = name
    app.status = status
    app.default_notify_url = notify_url
    app.default_return_url = return_url
    app.allowed_domains = "\n".join(domains)
    app.allowed_query_ips = "\n".join(query_ips)
    app.allowed_channels = ",".join(channels)
    app.fee_bps = fee_bps
    app.timeout_minutes = timeout
    app.mid = mid
    if key:
        app.key_enc = encrypt_secret(key)
    return input_secrets, key


def create_app(db: Session, merchant_id: int, payload: dict) -> tuple[MerchantApp, dict]:
    merchant = db.scalar(
        select(Merchant).where(Merchant.id == merchant_id).with_for_update()
    )
    if merchant is None:
        raise not_found("商户不存在")
    app = MerchantApp(
        public_id=new_token("app_", 10),
        merchant_id=merchant_id,
        name="",
        status="active",
        allowed_channels="wechat_qr,alipay_qr",
        fee_bps=0,
        timeout_minutes=5,
    )
    db.add(app)
    db.flush()
    _clean_app_payload(db, app, payload, creating=True)
    publish_app(db, app)
    db.flush()
    return app, {
        "key": decrypt_secret(app.key_enc),
    }


def _default_app_payload(db: Session) -> dict:
    """Use the same ordinary, editable defaults as a first application."""
    enabled_channels = list(
        db.scalars(
            select(ChannelAccount.code)
            .where(ChannelAccount.enabled.is_(True))
            .order_by(ChannelAccount.sort_order, ChannelAccount.id)
        )
    )
    return {
        "name": DEFAULT_APP_NAME,
        "status": "active",
        "allowed_channels": enabled_channels,
        "fee_bps": DEFAULT_APP_FEE_BPS,
        "timeout_minutes": 5,
        "default_notify_url": "",
        "default_return_url": "",
        "allowed_domains": "",
        "allowed_query_ips": "",
    }


def ensure_first_app(db: Session, merchant_id: int) -> tuple[MerchantApp | None, bool]:
    """Create the ordinary default app only when the merchant has no app at all.

    Locking the merchant row serializes this check with manual creation and
    concurrent approval requests. Disabled or renamed apps still count as
    existing, so the default is never recreated for an established merchant.
    """
    merchant = db.scalar(
        select(Merchant).where(Merchant.id == merchant_id).with_for_update()
    )
    if merchant is None:
        raise not_found("商户不存在")
    existing_id = db.scalar(
        select(MerchantApp.id)
        .where(MerchantApp.merchant_id == merchant_id)
        .with_for_update()
        .limit(1)
    )
    if existing_id is not None:
        return None, False
    app, _ = create_app(db, merchant_id, _default_app_payload(db))
    return app, True


def update_app(db: Session, app: MerchantApp, payload: dict) -> tuple[MerchantApp, dict | None]:
    secrets_out, _ = _clean_app_payload(db, app, payload, creating=False)
    publish_app(db, app)
    db.flush()
    return app, secrets_out


def rotate_secret(db: Session, app: MerchantApp) -> str:
    secret = generate_key()
    app.key_enc = encrypt_secret(secret)
    publish_app(db, app)
    db.flush()
    return secret


def channel_fee_for_app(app: MerchantApp) -> int:
    return app.fee_bps


def ensure_owner(db: Session, merchant_id: int, user_id: int) -> None:
    member = db.scalar(
        select(MerchantMember).where(
            MerchantMember.user_id == user_id,
            MerchantMember.merchant_id == merchant_id,
        )
    )
    if member is None or member.role != "owner":
        raise bad_request("需要商户所有者执行此操作")


def update_merchant_profile(db: Session, merchant: Merchant, payload: dict) -> Merchant:
    name = str(payload.get("name", merchant.name)).strip()
    if not name or len(name) > 100:
        raise bad_request("商户名称不能为空且不能超过 100 个字符")
    merchant.name = name
    merchant.contact_name = str(payload.get("contact_name", merchant.contact_name))[:80]
    merchant.contact_email = str(payload.get("contact_email", merchant.contact_email))[:255]
    merchant.contact_phone = str(payload.get("contact_phone", merchant.contact_phone))[:40]
    merchant.remark = str(payload.get("remark", merchant.remark))[:500]
    republish_merchant(db, merchant.id)
    db.flush()
    return merchant


def list_merchant_members(db: Session, merchant_id: int) -> list[dict]:
    rows = db.execute(
        select(MerchantMember, User)
        .join(User, User.id == MerchantMember.user_id)
        .where(MerchantMember.merchant_id == merchant_id)
        .order_by(MerchantMember.id)
    ).all()
    return [
        {
            "id": member.id,
            "user_id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "role": member.role,
            "role_label": MERCHANT_ROLE_LABELS.get(member.role, member.role),
            "created_at": iso_utc(member.created_at),
        }
        for member, user in rows
    ]


def add_merchant_member(
    db: Session, merchant_id: int, email: str, role: str
) -> MerchantMember:
    if role not in MERCHANT_ROLE_PERMISSIONS:
        raise bad_request("成员角色不正确")
    user = db.scalar(select(User).where(User.email == (email or "").strip().lower()))
    if user is None:
        raise not_found("该邮箱尚未注册，请先让对方注册账号")
    existing = db.scalar(
        select(MerchantMember).where(
            MerchantMember.user_id == user.id,
            MerchantMember.merchant_id == merchant_id,
        )
    )
    if existing:
        raise conflict("该用户已经是此商户成员")
    member = MerchantMember(user_id=user.id, merchant_id=merchant_id, role=role)
    db.add(member)
    db.flush()
    return member


def change_member_role(db: Session, member: MerchantMember, role: str) -> MerchantMember:
    if role not in MERCHANT_ROLE_PERMISSIONS:
        raise bad_request("成员角色不正确")
    if member.role == "owner" and role != "owner":
        owners = list(
            db.scalars(
                select(MerchantMember).where(
                    MerchantMember.merchant_id == member.merchant_id,
                    MerchantMember.role == "owner",
                )
            )
        )
        if len(owners) <= 1:
            raise bad_request("商户至少需要保留一个所有者")
    member.role = role
    db.flush()
    return member
