from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.errors import AppError
from app.models import (
    AppPublication,
    Merchant,
    MerchantApp,
    User,
    WalletLedger,
)
from app.services.auth import hash_password
from app.services.control import create_merchant, publish_app
from app.services.payments import (
    confirm_payment,
    create_payment,
    create_recharge_order,
    create_refund,
)
from app.services.wallets import (
    BILL_ADMIN_RECHARGE,
    credit_admin,
    wallet_balance,
)


def _configure_merchant(db, data, rate: int, fund: int = 0):
    merchant = db.get(Merchant, data["merchant_id"])
    assert merchant is not None
    merchant.commission_rate_bps = rate
    app = db.get(MerchantApp, data["app_id"])
    assert app is not None
    publish_app(db, app)
    if fund:
        credit_admin(
            db,
            merchant_id=merchant.id,
            amount=fund,
            bill_type=BILL_ADMIN_RECHARGE,
            idempotency_key=f"commission-test-fund:{merchant.public_id}:{fund}",
            operator_name="测试",
            reason="测试资金",
        )
    db.commit()
    return db.get(AppPublication, data["app_id"])


def _sale(db, publication, order_no: str, amount: int = 10000):
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description="commission",
        channel="wechat_qr",
        channel_type=1,
    )
    db.commit()
    return payment


def test_new_merchant_default_rate_and_snapshot(data):
    db = SessionLocal()
    try:
        owner = User(
            email="rate-owner@test.local",
            password_hash=hash_password("Merchant@123456"),
            display_name="费率商户",
            status="active",
        )
        db.add(owner)
        db.flush()
        defaulted = create_merchant(db, name="默认费率商户", owner_user_id=owner.id)
        assert defaulted.commission_rate_bps == 200
        explicit = create_merchant(
            db, name="零费率商户", owner_user_id=owner.id, commission_rate_bps=0
        )
        assert explicit.commission_rate_bps == 0
    finally:
        db.close()

    db = SessionLocal()
    try:
        publication = _configure_merchant(db, data, 200, fund=100000)
        old_order = _sale(db, publication, "RATE-OLD", 10000)
        assert old_order.commission_rate_bps == 200
        merchant = db.get(Merchant, data["merchant_id"])
        merchant.commission_rate_bps = 100
        app = db.get(MerchantApp, data["app_id"])
        publish_app(db, app)
        db.commit()
        old_order = confirm_payment(
            db, old_order, amount=old_order.amount, currency="CNY"
        )
        db.commit()
        assert old_order.commission_amount == 200
        new_order = _sale(db, db.get(AppPublication, data["app_id"]), "RATE-NEW", 10000)
        assert new_order.commission_rate_bps == 100
        new_order = confirm_payment(
            db, new_order, amount=new_order.amount, currency="CNY"
        )
        db.commit()
        assert new_order.commission_amount == 100
        assert wallet_balance(db, data["merchant_id"]) == 100000 - 300
    finally:
        db.close()


def test_insufficient_balance_blocks_sale_but_recharge_is_allowed(data):
    db = SessionLocal()
    try:
        publication = _configure_merchant(db, data, 200)
        with pytest.raises(AppError) as exc:
            _sale(db, publication, "NO-FUNDS", 10000)
        assert exc.value.code == "INSUFFICIENT_PREPAID_BALANCE"

        owner = db.get(User, data["owner_id"])
        target = create_merchant(
            db, name="充值目标商户", owner_user_id=owner.id, commission_rate_bps=0
        )
        db.flush()
        recharge = create_recharge_order(
            db,
            publication,
            beneficiary_merchant_id=target.id,
            beneficiary_merchant_name="充值目标商户",
            amount=5000,
            channel_type=1,
            request_no="no-funds-recharge",
        )
        db.commit()
        assert recharge.business_type == "recharge"

        merchant = db.get(Merchant, data["merchant_id"])
        merchant.commission_rate_bps = 0
        publish_app(db, db.get(MerchantApp, data["app_id"]))
        db.commit()
        zero_rate = _sale(db, db.get(AppPublication, data["app_id"]), "ZERO-RATE", 10000)
        assert zero_rate.commission_rate_bps == 0
    finally:
        db.close()


def test_pending_orders_can_overdraw_and_new_orders_are_blocked(data):
    db = SessionLocal()
    try:
        publication = _configure_merchant(db, data, 200, fund=200)
        first = _sale(db, publication, "OVERDRAW-1", 10000)
        second = _sale(db, publication, "OVERDRAW-2", 10000)
        first = confirm_payment(db, first, amount=first.amount, currency="CNY")
        db.commit()
        assert wallet_balance(db, data["merchant_id"]) == 0
        second = confirm_payment(db, second, amount=second.amount, currency="CNY")
        db.commit()
        assert wallet_balance(db, data["merchant_id"]) == -200
        assert second.commission_amount == 200
        with pytest.raises(AppError) as exc:
            _sale(db, publication, "OVERDRAW-3", 10000)
        assert exc.value.code == "INSUFFICIENT_PREPAID_BALANCE"
    finally:
        db.close()


def test_confirm_charges_once_and_refund_returns_proportionally(data):
    db = SessionLocal()
    try:
        publication = _configure_merchant(db, data, 200, fund=1000)
        payment = _sale(db, publication, "REFUND-COMMISSION", 10000)
        payment = confirm_payment(db, payment, amount=payment.amount, currency="CNY")
        db.commit()
        assert payment.commission_amount == 200
        assert wallet_balance(db, data["merchant_id"]) == 800
        confirm_payment(db, payment, amount=payment.amount, currency="CNY")
        db.commit()
        assert wallet_balance(db, data["merchant_id"]) == 800

        create_refund(db, payment, amount=3000, reason="partial-1")
        db.commit()
        db.refresh(payment)
        assert payment.commission_refunded_amount == 60
        assert wallet_balance(db, data["merchant_id"]) == 860
        create_refund(db, payment, amount=7000, reason="partial-2")
        db.commit()
        db.refresh(payment)
        assert payment.commission_refunded_amount == 200
        assert wallet_balance(db, data["merchant_id"]) == 1000
        entries = list(
            db.scalars(
                select(WalletLedger)
                .where(WalletLedger.payment_id == payment.id)
                .order_by(WalletLedger.id)
            )
        )
        assert [entry.bill_type for entry in entries] == [
            "commission",
            "commission_refund",
            "commission_refund",
        ]
        assert [entry.amount for entry in entries] == [-200, 60, 140]
    finally:
        db.close()


def test_personal_qr_commission_uses_order_amount(data):
    db = SessionLocal()
    try:
        publication = _configure_merchant(db, data, 200, fund=200)
        payment = create_payment(
            db,
            publication,
            merchant_order_no="QR-COMMISSION",
            amount=10000,
            payable_amount=10001,
            currency="CNY",
            description="qr commission",
            channel="wechat_qr",
            channel_type=1,
        )
        db.commit()
        payment = confirm_payment(
            db, payment, amount=payment.amount, currency="CNY"
        )
        db.commit()
        assert payment.amount == 10001
        assert payment.commission_amount == 200
        assert wallet_balance(db, data["merchant_id"]) == 0
    finally:
        db.close()


def test_zero_rate_does_not_charge_commission(data):
    db = SessionLocal()
    try:
        publication = _configure_merchant(db, data, 0)
        payment = _sale(db, publication, "ZERO-COMMISSION", 10000)
        payment = confirm_payment(db, payment, amount=payment.amount, currency="CNY")
        db.commit()
        assert payment.commission_amount == 0
        entries = list(
            db.scalars(
                select(WalletLedger).where(WalletLedger.payment_id == payment.id)
            )
        )
        assert entries == []
    finally:
        db.close()
