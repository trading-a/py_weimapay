from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.timeutil import now_utc
from app.models import AppPublication, Merchant, MerchantApp, Payment, QrCode
from app.services.control import publish_app
from app.services.wallets import BILL_ADMIN_RECHARGE, credit_admin
from app.services.payments import (
    confirm_payment,
    create_payment,
    create_refund,
    start_attempt,
)
from conftest import enable_personal_qr, login


def _enable_commission(data, rate=50):
    db = SessionLocal()
    try:
        merchant = db.get(Merchant, data["merchant_id"])
        assert merchant is not None
        merchant.commission_rate_bps = rate
        app = db.get(MerchantApp, data["app_id"])
        assert app is not None
        publish_app(db, app)
        credit_admin(
            db,
            merchant_id=merchant.id,
            amount=100000,
            bill_type=BILL_ADMIN_RECHARGE,
            idempotency_key=f"stat-fund:{merchant.public_id}",
            operator_name="测试",
            reason="统计测试资金",
        )
        db.commit()
    finally:
        db.close()


def _payment(db, publication, order_no, amount, channel, *, paid=True, created_at=None):
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description="stats",
        channel=channel,
        notify_url="",
    )
    if paid:
        attempt = start_attempt(db, payment, publication, channel_code=channel)
        payment = confirm_payment(
            db,
            payment,
            provider_transaction_id="stats-" + order_no,
            amount=amount,
            currency="CNY",
            attempt_public_id=attempt.public_id,
        )
    if created_at is not None:
        payment.created_at = created_at
        if payment.paid_at:
            payment.paid_at = created_at + timedelta(seconds=30)
    db.commit()
    return payment


def test_statistics_trends_channels_status_and_filters(management, data):
    _enable_commission(data)
    db = SessionLocal()
    try:
        publication = db.get(AppPublication, data["app_id"])
        first = _payment(db, publication, "STAT-0001", 1000, "wechat_qr")
        second = _payment(db, publication, "STAT-0002", 2000, "alipay_qr")
        third = _payment(db, publication, "STAT-0003", 500, "wechat_qr")
        _payment(db, publication, "STAT-PENDING", 700, "wechat_qr", paid=False)
        old = _payment(
            db,
            publication,
            "STAT-OLD",
            900,
            "wechat_qr",
            created_at=now_utc() - timedelta(days=45),
        )
        create_refund(db, first, amount=300, reason="stat")
        db.commit()
    finally:
        db.close()

    me = login(management, data["merchant_email"], data["merchant_password"])
    response = management.get("/api/console/statistics", params={"days": 30})
    assert response.status_code == 200, response.text
    stats = response.json()
    assert stats["range"]["days"] == 30
    assert stats["range"]["timezone"] == "Asia/Shanghai"
    assert stats["totals"]["paid_amount"] == 3500
    assert stats["totals"]["paid_count"] == 3
    assert stats["totals"]["refund_amount"] == 300
    assert stats["totals"]["refund_count"] == 1
    assert stats["totals"]["net_amount"] == 3200
    assert stats["totals"]["commission_amount"] == 18
    assert stats["totals"]["created_count"] == 4
    assert stats["totals"]["average_ticket"] == 1166
    assert len(stats["daily"]) == 30
    assert sum(day["paid_amount"] for day in stats["daily"]) == 3500
    assert sum(day["refund_amount"] for day in stats["daily"]) == 300
    channels = {item["channel"]: item for item in stats["channels"]}
    assert channels["wechat_qr"]["paid_amount"] == 1500
    assert channels["wechat_qr"]["paid_count"] == 2
    assert channels["alipay_qr"]["paid_amount"] == 2000
    assert sum(item["share_bps"] for item in stats["channels"]) in {9999, 10000, 10001}
    statuses = {item["status"]: item for item in stats["status_breakdown"]}
    assert statuses["succeeded"]["count"] == 3
    assert statuses["pending"]["count"] == 1
    assert stats["apps"][0]["paid_amount"] == 3500
    assert stats["merchants"][0]["merchant_id"] == data["merchant_id"]

    only_alipay = management.get(
        "/api/console/statistics", params={"days": 30, "channel": "alipay_qr"}
    ).json()
    assert only_alipay["totals"]["paid_amount"] == 2000
    assert only_alipay["totals"]["paid_count"] == 1
    assert [c["channel"] for c in only_alipay["channels"]] == ["alipay_qr"]
    assert only_alipay["totals"]["created_count"] == 1

    long_range = management.get("/api/console/statistics", params={"days": 60}).json()
    assert long_range["totals"]["paid_amount"] == 4400
    assert long_range["totals"]["paid_count"] == 4


def _qr_payment(db, publication, order_no, amount, qr_id, qr_name, *, refund=0):
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description="qr stats",
        channel="wechat_qr",
        channel_type=1,
        qrcode_public_id=qr_id,
        qrcode_name=qr_name,
        qr_mode="any",
        notify_url="",
    )
    payment = confirm_payment(
        db,
        payment,
        provider_transaction_id="qr-stats-" + order_no,
        amount=amount,
        currency="CNY",
    )
    if refund:
        create_refund(db, payment, amount=refund, reason="qr stat refund")
    db.commit()
    return payment


def test_statistics_by_qrcode_names_refunds_other_and_idle(management, data):
    _enable_commission(data)
    qr_a = enable_personal_qr(data, name="前台收款码", content="wxp://stats-a")
    qr_b = enable_personal_qr(data, name="后厨收款码", content="wxp://stats-b")
    qr_c = enable_personal_qr(data, name="闲置码", content="wxp://stats-c")

    db = SessionLocal()
    try:
        publication = db.get(AppPublication, data["app_id"])
        assert publication is not None
        _qr_payment(db, publication, "QR-STAT-A1", 1000, qr_a.public_id, "前台收款码", refund=300)
        _qr_payment(db, publication, "QR-STAT-A2", 2000, qr_a.public_id, "前台收款码")
        _qr_payment(db, publication, "QR-STAT-B1", 1500, qr_b.public_id, "后厨收款码")
        # 测试渠道/历史未关联二维码的支付。
        _qr_payment(db, publication, "QR-STAT-OTHER", 500, None, "")
        # 只退款发生在统计区间、成功收款发生在区间外的历史码。
        historical = _qr_payment(db, publication, "QR-STAT-HIST", 700, "qr_hist_refund", "历史退款码")
        historical.paid_at = now_utc() - timedelta(days=45)
        db.commit()
        create_refund(db, historical, amount=200, reason="historical refund")
        db.commit()

        # 改名后使用当前资产名称；删除后使用支付单快照名称。
        qr_a_row = db.scalar(select(QrCode).where(QrCode.public_id == qr_a.public_id))
        qr_b_row = db.scalar(select(QrCode).where(QrCode.public_id == qr_b.public_id))
        assert qr_a_row is not None and qr_b_row is not None
        qr_a_row.name = "前台收款码（新）"
        db.delete(qr_b_row)
        db.flush()
        app = db.get(MerchantApp, data["app_id"])
        assert app is not None
        publish_app(db, app)
        db.commit()
    finally:
        db.close()

    me = login(management, data["merchant_email"], data["merchant_password"])
    stats = management.get("/api/console/statistics", params={"days": 30}).json()
    assert stats["totals"]["paid_amount"] == 5000
    assert stats["totals"]["refund_amount"] == 500
    assert sum(item["paid_amount"] for item in stats["qrcodes"]) + stats["qrcode_other"]["paid_amount"] == stats["totals"]["paid_amount"]
    assert sum(item["refund_amount"] for item in stats["qrcodes"]) + stats["qrcode_other"]["refund_amount"] == stats["totals"]["refund_amount"]
    assert stats["qrcode_other"]["paid_amount"] == 500
    assert stats["qrcode_other"]["paid_count"] == 1
    assert stats["qrcode_other"]["share_bps"] == 1000
    assert stats["idle_qrcode_count"] == 1
    assert stats["idle_qrcodes"][0]["qrcode_public_id"] == qr_c.public_id

    by_id = {item["qrcode_public_id"]: item for item in stats["qrcodes"]}
    assert [item["qrcode_public_id"] for item in stats["qrcodes"]][:2] == [qr_a.public_id, qr_b.public_id]
    qa = by_id[qr_a.public_id]
    assert qa["qrcode_name"] == "前台收款码（新）"
    assert qa["qrcode_status"] == "active"
    assert qa["paid_amount"] == 3000 and qa["paid_count"] == 2
    assert qa["refund_amount"] == 300 and qa["refund_count"] == 1
    assert qa["net_amount"] == 2700 and qa["commission_amount"] == 15
    assert qa["average_ticket"] == 1500 and qa["share_bps"] == 6000
    assert len(qa["trend"]) == 30 and sum(qa["trend"]) == 3000

    qb = by_id[qr_b.public_id]
    assert qb["qrcode_name"] == "后厨收款码"
    assert qb["qrcode_status"] == "deleted"
    assert qb["paid_amount"] == 1500 and qb["paid_count"] == 1
    assert qb["share_bps"] == 3000
    assert qb["refund_amount"] == 0

    hist = by_id["qr_hist_refund"]
    assert hist["qrcode_name"] == "历史退款码"
    assert hist["qrcode_status"] == "deleted"
    assert hist["paid_amount"] == 0 and hist["paid_count"] == 0
    assert hist["refund_amount"] == 200 and hist["refund_count"] == 1
    assert hist["net_amount"] == -200
    assert all(value == 0 for value in hist["trend"])

    only_wechat = management.get(
        "/api/console/statistics", params={"days": 30, "channel": "wechat_qr"}
    ).json()
    assert only_wechat["totals"]["paid_amount"] == 5000
    assert len(only_wechat["qrcodes"]) == 3
    only_alipay = management.get(
        "/api/console/statistics", params={"days": 30, "channel": "alipay_qr"}
    ).json()
    assert only_alipay["qrcodes"] == []
    assert only_alipay["qrcode_other"]["paid_amount"] == 0
    assert only_alipay["idle_qrcode_count"] == 0

    only_app = management.get(
        "/api/console/statistics",
        params={"days": 30, "app_public_id": data["app_public_id"]},
    ).json()
    assert only_app["totals"]["paid_amount"] == 5000
    assert only_app["idle_qrcode_count"] == 1
