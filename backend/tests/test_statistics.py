from __future__ import annotations

from datetime import timedelta

from app.core.db import SessionLocal
from app.core.timeutil import now_utc
from app.models import AppPublication, Payment
from app.services.payments import (
    confirm_payment,
    create_payment,
    create_refund,
    start_attempt,
)
from conftest import login


def _payment(db, publication, order_no, amount, channel, *, paid=True, created_at=None):
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description="stats",
        api_mode="v2",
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
    assert "merchant:stats:read" in me["permissions"]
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
    assert stats["totals"]["fee_amount"] == 18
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
