from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.core.errors import AppError
from app.models import AppPublication, GatewayBase, NotificationJob, Payment, Refund
from app.services.payments import (
    close_payment,
    confirm_payment,
    create_payment,
    create_refund,
    expire_due_payments,
    fee_for,
    get_active_attempt,
    money_from_decimal,
    serialize_payment,
    start_attempt,
)


def _publication(db, data):
    return db.get(AppPublication, data["app_id"])


def _paid_payment(db, data, order_no="SVC-0001", amount=1000):
    publication = _publication(db, data)
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description="service test",
        api_mode="v2",
        channel="wechat_qr",
    )
    attempt = start_attempt(db, payment, publication, channel_code="wechat_qr")
    payment = confirm_payment(
        db,
        payment,
        provider_transaction_id="test-tx-" + order_no,
        amount=amount,
        currency="CNY",
        attempt_public_id=attempt.public_id,
    )
    db.commit()
    return payment


def test_money_and_fee_calculation():
    assert money_from_decimal("0.1") == 10
    assert money_from_decimal("1.00") == 100
    with pytest.raises(AppError):
        money_from_decimal("1.001")
    with pytest.raises(AppError):
        money_from_decimal("0")
    assert fee_for(1000, 50) == 5
    assert fee_for(1, 50) == 0
    assert fee_for(999, 38) == 4


def test_late_verified_success_is_accepted_after_expiry(data):
    db = SessionLocal()
    try:
        publication = _publication(db, data)
        payment = create_payment(
            db,
            publication,
            merchant_order_no="LATE-0001",
            amount=1000,
            currency="CNY",
            description="late",
            api_mode="v2",
            channel="wechat_qr",
        )
        attempt = start_attempt(db, payment, publication, channel_code="wechat_qr")
        db.refresh(payment)
        payment.status = "expired"
        payment.version += 1
        payment.updated_at = payment.updated_at
        db.commit()
        payment = confirm_payment(
            db,
            payment,
            provider_transaction_id="late-tx",
            amount=1000,
            currency="CNY",
            attempt_public_id=attempt.public_id,
        )
        db.commit()
        assert payment.status == "succeeded"
        assert payment.paid_at is not None
        assert payment.fee_amount == 5
        db.refresh(attempt)
        assert attempt.status == "succeeded"
    finally:
        db.close()


def test_confirmation_rejects_amount_mismatch(data):
    db = SessionLocal()
    try:
        publication = _publication(db, data)
        payment = create_payment(
            db,
            publication,
            merchant_order_no="AMOUNT-0001",
            amount=1000,
            currency="CNY",
            description="amount",
            api_mode="v2",
            channel="wechat_qr",
        )
        attempt = start_attempt(db, payment, publication, channel_code="wechat_qr")
        db.commit()
        with pytest.raises(AppError) as exc:
            confirm_payment(
                db,
                payment,
                amount=999,
                currency="CNY",
                attempt_public_id=attempt.public_id,
            )
        assert exc.value.code == "AMOUNT_MISMATCH"
        db.rollback()
        db.refresh(payment)
        assert payment.status == "requires_action"
    finally:
        db.close()


def test_refund_capacity_and_paid_close_conflict(data):
    db = SessionLocal()
    try:
        payment = _paid_payment(db, data, "REFUND-0001", 1000)
        first = create_refund(db, payment, amount=600, reason="partial")
        db.commit()
        assert first.status == "succeeded"
        db.refresh(payment)
        assert payment.refunded_amount == 600
        assert payment.refund_pending_amount == 0
        with pytest.raises(AppError) as exc:
            create_refund(db, payment, amount=500)
        assert exc.value.code == "REFUND_EXCEEDS_AVAILABLE"
        db.rollback()
        db.refresh(payment)
        second = create_refund(db, payment, amount=400)
        db.commit()
        assert second.status == "succeeded"
        db.refresh(payment)
        assert payment.refunded_amount == 1000
        with pytest.raises(AppError):
            create_refund(db, payment, amount=1)
        db.rollback()
        with pytest.raises(AppError) as close_exc:
            close_payment(db, payment)
        assert close_exc.value.code == "PAYMENT_ALREADY_PAID"
        assert db.scalar(select(func.count(Refund.id))) == 2
    finally:
        db.close()


def test_close_pending_and_expire_worker_paths(data):
    db = SessionLocal()
    try:
        publication = _publication(db, data)
        pending = create_payment(
            db,
            publication,
            merchant_order_no="CLOSE-0001",
            amount=500,
            currency="CNY",
            description="close",
            api_mode="v2",
        )
        db.commit()
        canceled = close_payment(db, pending)
        db.commit()
        assert canceled.status == "canceled"

        expiring = create_payment(
            db,
            publication,
            merchant_order_no="EXPIRE-0001",
            amount=500,
            currency="CNY",
            description="expire",
            api_mode="v2",
            channel="wechat_qr",
        )
        start_attempt(db, expiring, publication, channel_code="wechat_qr")
        db.commit()
        db.refresh(expiring)
        expiring.expires_at = expiring.created_at.replace(year=2020)
        db.commit()
        count = expire_due_payments(db)
        db.commit()
        assert count >= 1
        db.refresh(expiring)
        assert expiring.status == "expired"
        assert expiring.active_attempt_id is None
    finally:
        db.close()

