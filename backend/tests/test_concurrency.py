from __future__ import annotations

import threading

import pytest
from sqlalchemy import func, select

from app.core.db import SessionLocal, engine
from app.core.errors import AppError
from app.models import AppPublication, NotificationJob, Payment, Refund
from app.services.payments import (
    confirm_payment,
    create_payment,
    create_refund,
    get_active_attempt,
    start_attempt,
)

pytestmark = pytest.mark.skipif(
    engine.dialect.name == "sqlite",
    reason="SQLite 只有一个写者；并发退款/确认由 MySQL/PostgreSQL 集成测试验证",
)


def _paid(data, order_no: str):
    db = SessionLocal()
    try:
        publication = db.get(AppPublication, data["app_id"])
        payment = create_payment(
            db,
            publication,
            merchant_order_no=order_no,
            amount=1000,
            currency="CNY",
            description="concurrency",
            api_mode="v2",
            channel="wechat_qr",
        )
        attempt = start_attempt(db, payment, publication, channel_code="wechat_qr")
        payment = confirm_payment(
            db,
            payment,
            provider_transaction_id="cc-tx-1",
            amount=1000,
            currency="CNY",
            attempt_public_id=attempt.public_id,
        )
        db.commit()
        return payment.id
    finally:
        db.close()


def test_concurrent_refunds_never_exceed_captured_amount(data):
    payment_id = _paid(data, "CONCURRENT-REFUND-1")
    barrier = threading.Barrier(2)
    results: list[tuple[str, str]] = []
    lock = threading.Lock()

    def worker():
        db = SessionLocal()
        try:
            payment = db.get(Payment, payment_id)
            barrier.wait(timeout=10)
            refund = create_refund(db, payment, amount=600, reason="race")
            db.commit()
            value = ("ok", refund.status)
        except AppError as exc:
            db.rollback()
            value = ("error", exc.code)
        except Exception as exc:  # pragma: no cover - 错误信息用于定位数据库并发问题
            db.rollback()
            value = ("unexpected", type(exc).__name__)
        finally:
            db.close()
        with lock:
            results.append(value)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert sorted(results) == [("error", "REFUND_EXCEEDS_AVAILABLE"), ("ok", "succeeded")]
    db = SessionLocal()
    try:
        payment = db.get(Payment, payment_id)
        assert payment.refunded_amount == 600
        assert db.scalar(select(func.count(Refund.id))) == 1
    finally:
        db.close()


def test_concurrent_confirmation_writes_one_outbox_event(data):
    db = SessionLocal()
    try:
        publication = db.get(AppPublication, data["app_id"])
        payment = create_payment(
            db,
            publication,
            merchant_order_no="CONCURRENT-CONFIRM-1",
            amount=1000,
            currency="CNY",
            description="confirm race",
            api_mode="v2",
            channel="wechat_qr",
            notify_url="http://merchant.test/notify",
        )
        attempt = start_attempt(db, payment, publication, channel_code="wechat_qr")
        db.commit()
        payment_id = payment.id
        attempt_id = attempt.public_id
    finally:
        db.close()

    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def worker():
        session = SessionLocal()
        try:
            loaded = session.get(Payment, payment_id)
            barrier.wait(timeout=10)
            result = confirm_payment(
                session,
                loaded,
                provider_transaction_id="cc-provider-1",
                amount=1000,
                currency="CNY",
                attempt_public_id=attempt_id,
            )
            session.commit()
            value = result.status
        except AppError as exc:
            session.rollback()
            value = exc.code
        except Exception as exc:  # pragma: no cover
            session.rollback()
            value = type(exc).__name__
        finally:
            session.close()
        with lock:
            results.append(value)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert "succeeded" in results
    assert all(value in {"succeeded", "PAYMENT_STATE_CONFLICT"} for value in results)

    verify = SessionLocal()
    try:
        payment = verify.get(Payment, payment_id)
        assert payment.status == "succeeded"
        assert payment.notify_acknowledged is False
        assert verify.scalar(
            select(func.count(NotificationJob.id)).where(NotificationJob.payment_id == payment_id)
        ) == 1
        attempt = get_active_attempt(verify, payment)
        assert attempt is not None and attempt.status == "succeeded"
    finally:
        verify.close()

