from __future__ import annotations

import random
from datetime import timedelta

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.crypto import encrypt_secret
from app.core.db import SessionLocal, engine
from app.core.timeutil import now_utc
from app.models import (
    AppPublication,
    ChannelAccount,
    Merchant,
    MerchantApp,
    Payment,
    User,
    create_all_models,
)
from app.services.auth import hash_password
from app.services.control import (
    create_app,
    create_merchant,
    publish_app,
)
from app.services.wallets import BILL_ADMIN_RECHARGE, credit_admin
from app.services.payments import (
    close_payment,
    confirm_payment,
    create_payment,
    start_attempt,
)

DEV_MERCHANT_EMAIL = "merchant@weimapay.local"
DEV_MERCHANT_PASSWORD = "Merchant@123456"
DEV_PLATFORM_ENTRY_EMAIL = "admin@weimapay.local"
DEV_PLATFORM_ENTRY_PASSWORD = "Admin@123456"
DEV_MID = "10001"
DEV_KEY = "demoKey2026ChangeMe"


def seed_dev() -> None:
    settings = get_settings()
    if settings.production:
        raise RuntimeError("禁止在生产环境写入演示数据")
    create_all_models(engine)
    db = SessionLocal()
    try:
        channels = [
            ("wechat_qr", "微信支付", 1, 1),
            ("alipay_qr", "支付宝", 2, 2),
        ]
        for code, display, channel_type, order in channels:
            if db.scalar(select(ChannelAccount).where(ChannelAccount.code == code)) is None:
                db.add(
                    ChannelAccount(
                        code=code,
                        display_name=display,
                        channel_type=channel_type,
                        provider="test",
                        enabled=True,
                        fee_bps=0,
                        sort_order=order,
                    )
                )
        db.flush()

        # 商户后端的平台管理员账号只作为门户里的“平台管理”入口标记，
        # 不拥有任何平台权限；真正的平台管理在独立 platform_admin 后台。
        entry_user = db.scalar(select(User).where(User.email == DEV_PLATFORM_ENTRY_EMAIL))
        if entry_user is None:
            entry_user = User(
                email=DEV_PLATFORM_ENTRY_EMAIL,
                password_hash=hash_password(DEV_PLATFORM_ENTRY_PASSWORD),
                display_name="平台管理员",
                platform_role="admin",
                status="active",
            )
            db.add(entry_user)
            db.flush()

        merchant = db.scalar(select(Merchant).where(Merchant.name == "示例数字服务"))
        if merchant is None:
            owner = db.scalar(select(User).where(User.email == DEV_MERCHANT_EMAIL))
            if owner is None:
                owner = User(
                    email=DEV_MERCHANT_EMAIL,
                    password_hash=hash_password(DEV_MERCHANT_PASSWORD),
                    display_name="林舟",
                    status="active",
                )
                db.add(owner)
                db.flush()
            merchant = create_merchant(
                db,
                name="示例数字服务",
                owner_user_id=owner.id,
                contact_name="林舟",
                contact_email=DEV_MERCHANT_EMAIL,
                contact_phone="13800001234",
                remark="开发环境演示商户",
            )
            merchant.status = "active"
            merchant.approved_at = now_utc()

            pending_owner = User(
                email="pending@weimapay.local",
                password_hash=hash_password("Pending@123456"),
                display_name="周予",
                status="active",
            )
            db.add(pending_owner)
            db.flush()
            pending = create_merchant(
                db,
                name="青禾内容工作室",
                owner_user_id=pending_owner.id,
                contact_name="周予",
                contact_email="pending@weimapay.local",
                contact_phone="13900005678",
                remark="等待平台审核的开发环境商户",
            )
            db.flush()
        else:
            owner = db.scalar(select(User).where(User.email == DEV_MERCHANT_EMAIL))

        app = db.scalar(
            select(MerchantApp).where(
                MerchantApp.merchant_id == merchant.id, MerchantApp.name == "主站收款"
            )
        )
        if app is None:
            app, _secrets = create_app(
                db,
                merchant.id,
                {
                    "name": "主站收款",
                    "mid": DEV_MID,
                    "key": DEV_KEY,
                    "allowed_channels": "wechat_qr,alipay_qr",
                    "fee_bps": 38,
                    "timeout_minutes": 5,
                },
            )
            app.key_enc = encrypt_secret(DEV_KEY)
            publish_app(db, app)
            db.commit()

        credit_admin(
            db,
            merchant_id=merchant.id,
            amount=100000,
            bill_type=BILL_ADMIN_RECHARGE,
            idempotency_key=f"seed_dev:{merchant.public_id}",
            operator_name="系统演示",
            reason="开发演示资金",
        )
        publication = db.get(AppPublication, app.id)
        if db.scalar(select(func.count(Payment.id)).where(Payment.app_id == app.id)) == 0:
            rng = random.Random(20261223)
            channels_pool = ["wechat_qr", "alipay_qr"]
            for day in range(12, 0, -1):
                created = now_utc() - timedelta(days=day, hours=2 + rng.random() * 6)
                amount = rng.choice([990, 1990, 2990, 5900, 9900, 12900])
                channel = channels_pool[day % 2]
                channel_type = 1 if channel == "wechat_qr" else 2
                payment = create_payment(
                    db,
                    publication,
                    merchant_order_no=f"DEMO-{20261200 + day}-{rng.randrange(1000, 9999)}",
                    amount=amount,
                    currency="CNY",
                    description="示例订单 · 数字会员",
                    channel=channel,
                    channel_type=channel_type,
                    expires_in=1800,
                )
                db.flush()
                start_attempt(db, payment, publication, channel_code=channel)
                confirm_payment(
                    db,
                    payment,
                    provider_transaction_id=f"demo_{day}_{rng.randrange(100000, 999999)}",
                    amount=payment.amount,
                    currency="CNY",
                    attempt_public_id=payment.active_attempt_id,
                )
                paid_at = created + timedelta(seconds=rng.randrange(25, 240))
                payment.created_at = created
                payment.paid_at = paid_at
                payment.finalized_at = paid_at
                payment.updated_at = paid_at
                payment.expires_at = created + timedelta(minutes=30)
            active_publication = db.get(AppPublication, app.id)
            pending_payment = create_payment(
                db,
                active_publication,
                merchant_order_no="DEMO-WAITING-0001",
                amount=6600,
                currency="CNY",
                description="等待付款的示例订单",
                channel="alipay_qr",
                channel_type=2,
            )
            expired_payment = create_payment(
                db,
                active_publication,
                merchant_order_no="DEMO-CANCELED-0002",
                amount=4500,
                currency="CNY",
                description="已取消的示例订单",
                channel="wechat_qr",
                channel_type=1,
            )
            close_payment(db, expired_payment)
        db.commit()
        print("开发数据已准备完成：")
        print(f"商户管理员  {DEV_MERCHANT_EMAIL} / {DEV_MERCHANT_PASSWORD}")
        print(f"平台管理入口账号  {DEV_PLATFORM_ENTRY_EMAIL} / {DEV_PLATFORM_ENTRY_PASSWORD}（不在商户后端授予平台权限）")
        print(f"待审核商户  pending@weimapay.local / Pending@123456")
        print(f"示例商户接口 mid={DEV_MID} key={DEV_KEY}")
        print("测试渠道不会产生真实扣款。")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
