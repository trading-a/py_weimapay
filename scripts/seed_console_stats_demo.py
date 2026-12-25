"""生成“商户控制台按收款二维码统计”的持久化演示数据。

只允许写入名字包含 console_stats_demo 的数据库，防止误清开发/生产数据。
默认由调用方通过 WM_DATABASE_URL 指定 SQLite 文件，例如：
    WM_DATABASE_URL=sqlite:///./data/console_stats_demo.db
"""
from __future__ import annotations

import hashlib
import io
import os
import random
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
os.chdir(BACKEND)
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import qrcode
from sqlalchemy import select

from app.core.config import get_settings
from app.core.crypto import new_token
from app.core.db import SessionLocal, engine
from app.core.timeutil import now_utc
from app.models import (
    AppPublication,
    ChannelAccount,
    ControlBase,
    GatewayBase,
    MerchantApp,
    PaymentAttempt,
    QrCode,
    create_all_models,
)
from app.seed import DEV_KEY, DEV_MID, DEV_MERCHANT_EMAIL, DEV_MERCHANT_PASSWORD, seed_dev
from app.services.control import publish_app
from app.services.payments import (
    close_payment,
    confirm_payment,
    create_payment,
    create_refund,
    start_attempt,
)


def _qr_png(text: str) -> bytes:
    image = qrcode.make(text)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _add_qr(
    db,
    app: MerchantApp,
    *,
    name: str,
    channel: str,
    content: str,
    amount_mode: str = "any",
    fixed_amount: int | None = None,
    status: str = "active",
) -> QrCode:
    image = _qr_png(content)
    qr = QrCode(
        public_id=new_token("qr_", 12),
        merchant_id=app.merchant_id,
        app_id=app.id,
        name=name,
        channel=channel,
        amount_mode=amount_mode,
        fixed_amount=fixed_amount,
        content=content,
        decoded_text=content,
        ocr_text="",
        image_data=image,
        image_mime="image/png",
        image_size=len(image),
        image_sha256=hashlib.sha256(image).hexdigest(),
        status=status,
    )
    db.add(qr)
    db.flush()
    return qr


def _qr_context(qr: QrCode, channel_type: int) -> dict:
    return {
        "public_id": qr.public_id,
        "name": qr.name,
        "channel": qr.channel,
        "channel_type": channel_type,
        "amount_mode": qr.amount_mode,
        "fixed_amount": qr.fixed_amount,
        "content": qr.content,
    }


def _stamp_payment(payment, paid_at, created_at=None) -> None:
    created_at = created_at or (paid_at - timedelta(minutes=2))
    payment.created_at = created_at
    payment.paid_at = paid_at
    payment.finalized_at = paid_at
    payment.updated_at = paid_at
    payment.expires_at = created_at + timedelta(minutes=30)


def _paid_personal_qr(
    db,
    publication: AppPublication,
    qr: QrCode,
    channel_type: int,
    order_no: str,
    amount: int,
    paid_at,
    description: str,
) -> None:
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description=description,
        channel=qr.channel,
        channel_type=channel_type,
        qrcode_public_id=qr.public_id,
        qrcode_name=qr.name,
        qr_mode=qr.amount_mode,
        notify_url="",
    )
    attempt = start_attempt(
        db,
        payment,
        publication,
        channel_code=qr.channel,
        context={"qrcode": _qr_context(qr, channel_type)},
    )
    payment = confirm_payment(
        db,
        payment,
        provider_transaction_id="demo_qr_" + order_no,
        amount=amount,
        currency="CNY",
        attempt_public_id=attempt.public_id,
    )
    _stamp_payment(payment, paid_at)
    attempt.created_at = payment.created_at
    attempt.completed_at = paid_at
    attempt.updated_at = paid_at
    attempt.expires_at = payment.expires_at
    db.flush()


def _refund_demo(
    db,
    publication: AppPublication,
    qr: QrCode,
    channel_type: int,
    order_no: str,
    amount: int,
    paid_at,
    refund_amount: int,
    description: str,
) -> None:
    """带二维码归属的测试渠道成功退款样例，用于展示退款/净额口径。"""
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description=description,
        channel=qr.channel,
        channel_type=channel_type,
        qrcode_public_id=qr.public_id,
        qrcode_name=qr.name,
        qr_mode=qr.amount_mode,
        notify_url="",
    )
    attempt_public = new_token("att_", 10)
    payment.status = "requires_action"
    payment.active_attempt_id = attempt_public
    payment.version += 1
    db.flush()
    attempt = PaymentAttempt(
        public_id=attempt_public,
        payment_id=payment.id,
        provider="test",
        channel=qr.channel,
        status="requires_action",
        amount=amount,
        currency="CNY",
        merchant_ref=f"{payment.public_id}:{attempt_public}"[:80],
        expires_at=payment.expires_at,
        created_at=payment.created_at,
        updated_at=payment.created_at,
    )
    db.add(attempt)
    db.flush()
    payment = confirm_payment(
        db,
        payment,
        provider_transaction_id="demo_refund_" + order_no,
        amount=amount,
        currency="CNY",
        attempt_public_id=attempt_public,
    )
    refund = create_refund(db, payment, amount=refund_amount, reason="演示退款：部分退款")
    refund_at = paid_at + timedelta(hours=3)
    refund.created_at = refund_at
    refund.completed_at = refund_at
    refund.updated_at = refund_at
    _stamp_payment(payment, paid_at)
    attempt.created_at = payment.created_at
    attempt.completed_at = paid_at
    attempt.updated_at = paid_at
    attempt.expires_at = payment.expires_at
    db.flush()


def _pending_qr(db, publication: AppPublication, qr: QrCode, channel_type: int, order_no: str, amount: int) -> None:
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description="待付款二维码订单",
        channel=qr.channel,
        channel_type=channel_type,
        qrcode_public_id=qr.public_id,
        qrcode_name=qr.name,
        qr_mode=qr.amount_mode,
        notify_url="",
    )
    start_attempt(
        db,
        payment,
        publication,
        channel_code=qr.channel,
        context={"qrcode": _qr_context(qr, channel_type)},
    )
    db.flush()


def main() -> None:
    settings = get_settings()
    if settings.production:
        raise SystemExit("生产环境禁止写入演示数据")
    if "console_stats_demo" not in settings.database_url:
        raise SystemExit("仅允许写入名称包含 console_stats_demo 的数据库")

    ControlBase.metadata.drop_all(engine)
    GatewayBase.metadata.drop_all(engine)
    create_all_models(engine)
    seed_dev()

    now = now_utc()
    rng = random.Random(20261225)
    with SessionLocal() as db:
        for channel in db.scalars(select(ChannelAccount)):
            if channel.code in {"wechat_qr", "alipay_qr"}:
                channel.provider = "personal_qr"
        app = db.scalar(select(MerchantApp).where(MerchantApp.mid == DEV_MID))
        assert app is not None
        app.allowed_domains = "127.0.0.1"
        app.default_return_url = ""
        app.default_notify_url = ""
        app.timeout_minutes = 60
        db.flush()

        qr_front = _add_qr(
            db,
            app,
            name="前台主力码",
            channel="wechat_qr",
            content="wxp://weimapay-demo-front",
        )
        qr_upstairs = _add_qr(
            db,
            app,
            name="后厨旧码",
            channel="wechat_qr",
            content="wxp://weimapay-demo-upstairs",
        )
        qr_alipay = _add_qr(
            db,
            app,
            name="支付宝主码",
            channel="alipay_qr",
            content="https://qr.alipay.com/weimapay-demo-alipay",
        )
        qr_fixed = _add_qr(
            db,
            app,
            name="固定88元套餐码",
            channel="wechat_qr",
            content="wxp://weimapay-demo-fixed88",
            amount_mode="fixed",
            fixed_amount=8800,
        )
        _add_qr(
            db,
            app,
            name="备用支付宝码（本期未收款）",
            channel="alipay_qr",
            content="https://qr.alipay.com/weimapay-demo-idle",
        )
        _add_qr(
            db,
            app,
            name="已停用旧码",
            channel="wechat_qr",
            content="wxp://weimapay-demo-disabled",
            status="disabled",
        )
        publish_app(db, app)
        db.commit()

        publication = db.get(AppPublication, app.id)
        assert publication is not None
        channel_types = {
            "wechat_qr": 1,
            "alipay_qr": 2,
        }
        paid_amounts = [880, 1280, 1880, 2580, 3680, 5200]
        qrs = [
            (qr_front, channel_types["wechat_qr"], "前台扫码订单"),
            (qr_upstairs, channel_types["wechat_qr"], "后厨扫码订单"),
            (qr_alipay, channel_types["alipay_qr"], "支付宝扫码订单"),
        ]
        for index in range(28):
            qr, channel_type, label = rng.choices(qrs, weights=[50, 25, 25], k=1)[0]
            paid_at = now - timedelta(days=rng.randint(0, 27), hours=rng.randint(0, 8), minutes=rng.randint(0, 59))
            amount = rng.choice(paid_amounts)
            _paid_personal_qr(
                db,
                publication,
                qr,
                channel_type,
                f"DEMO-QR-{index + 1:03d}",
                amount,
                paid_at,
                f"{label} · 演示订单",
            )

        for index in range(4):
            paid_at = now - timedelta(days=index * 4 + 1, hours=2)
            _paid_personal_qr(
                db,
                publication,
                qr_fixed,
                channel_types["wechat_qr"],
                f"DEMO-FIXED-{index + 1:02d}",
                8800,
                paid_at,
                "固定88元套餐 · 演示订单",
            )

        # 退款/净额演示：测试适配器尝试 + 二维码归属快照。
        _refund_demo(
            db,
            publication,
            qr_front,
            channel_types["wechat_qr"],
            "DEMO-REFUND-001",
            1880,
            now - timedelta(days=5, hours=3),
            500,
            "前台扫码订单 · 部分退款演示",
        )
        _refund_demo(
            db,
            publication,
            qr_alipay,
            channel_types["alipay_qr"],
            "DEMO-REFUND-002",
            2580,
            now - timedelta(days=11, hours=5),
            1000,
            "支付宝扫码订单 · 部分退款演示",
        )

        # 待付款样例，供状态分布和支付列表测试。
        _pending_qr(db, publication, qr_front, channel_types["wechat_qr"], "DEMO-PENDING-001", 6600)
        _pending_qr(db, publication, qr_alipay, channel_types["alipay_qr"], "DEMO-PENDING-002", 4500)

        # 一个取消的二维码订单。
        canceled = create_payment(
            db,
            publication,
            merchant_order_no="DEMO-CANCELED-QR-001",
            amount=1200,
            currency="CNY",
            description="已取消的二维码订单",
            channel=qr_front.channel,
            channel_type=channel_types["wechat_qr"],
            qrcode_public_id=qr_front.public_id,
            qrcode_name=qr_front.name,
            qr_mode="any",
            notify_url="",
        )
        close_payment(db, canceled)

        # 改名只影响后续新订单的显示名；历史统计按公开 ID 汇总并显示当前资产名。
        qr_front.name = "前台主力码·一楼收银"
        # 删除资产不删除支付单归属；历史统计使用支付单里的最近快照名。
        db.delete(qr_upstairs)
        db.flush()
        publish_app(db, app)
        db.commit()

        print("演示数据已生成：")
        print(f"商户登录邮箱：{DEV_MERCHANT_EMAIL}")
        print(f"商户登录密码：{DEV_MERCHANT_PASSWORD}")
        print(f"商户接入号：{DEV_MID}")
        print(f"数据库：{settings.database_url}")
        print("二维码：前台主力码、后厨旧码(已删除)、支付宝主码、固定88元套餐码、备用支付宝码(闲置)、已停用旧码")


if __name__ == "__main__":
    main()
