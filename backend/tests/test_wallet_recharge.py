from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.errors import AppError
from app.core.timeutil import now_utc
from app.models import (
    AppPublication,
    Merchant,
    MerchantApp,
    MerchantWallet,
    NotificationJob,
    Payment,
    RechargeSettings,
    User,
    WalletLedger,
)
from app.services.auth import hash_password
from app.services.control import create_app, create_merchant
from app.services.payments import (
    confirm_payment,
    create_recharge_order,
    create_refund,
    supplement_payment,
)
from app.services.recharge import availability, validate_amount
from app.services.wallets import (
    BILL_ADMIN_RECHARGE,
    credit_admin,
    grant_initial_gift,
    wallet_balance,
)


def _default_collector(db, data):
    merchant = create_merchant(
        db,
        name="充值收款商户",
        owner_user_id=data["owner_id"],
        commission_rate_bps=0,
    )
    merchant.status = "active"
    merchant.approved_at = now_utc()
    db.flush()
    app, _ = create_app(
        db,
        merchant.id,
        {
            "name": "充值收款应用",
            "status": "active",
            "allowed_channels": ["wechat_qr", "alipay_qr"],
            "timeout_minutes": 5,
        },
    )
    db.commit()
    return merchant, app


def _enable_recharge(db, data, **overrides):
    collector_merchant, collector_app = _default_collector(db, data)
    values = {
        "id": 1,
        "enabled": True,
        "collector_merchant_id": collector_merchant.id,
        "collector_app_id": collector_app.id,
        "preset_amounts": "[5000,10000]",
        "custom_amount_enabled": True,
        "min_amount": 100,
        "max_amount": 1000000,
        "updated_by_name": "测试",
    }
    values.update(overrides)
    settings = RechargeSettings(**values)
    db.add(settings)
    db.commit()
    return settings


def _new_recharge(db, data, amount=5000, request_no="req-1"):
    settings = db.scalar(select(RechargeSettings).order_by(RechargeSettings.id).limit(1))
    assert settings is not None
    publication = db.get(AppPublication, settings.collector_app_id)
    payment = create_recharge_order(
        db,
        publication,
        beneficiary_merchant_id=data["merchant_id"],
        beneficiary_merchant_name="测试商户",
        amount=amount,
        channel_type=1,
        request_no=request_no,
    )
    db.commit()
    db.refresh(payment)
    return payment


def test_recharge_success_credits_actual_amount_once(data):
    db = SessionLocal()
    try:
        _enable_recharge(db, data)
        payment = _new_recharge(db, data, amount=5000, request_no="once")
        assert payment.business_type == "recharge"
        assert payment.notify_url == ""
        assert payment.return_url == ""
        assert payment.beneficiary_merchant_id == data["merchant_id"]

        confirm_payment(db, payment, amount=payment.amount, currency="CNY")
        db.commit()
        db.refresh(payment)
        assert payment.status == "succeeded"
        assert wallet_balance(db, data["merchant_id"]) == 5000
        entries = list(db.scalars(select(WalletLedger).where(WalletLedger.merchant_id == data["merchant_id"])))
        assert len(entries) == 1
        assert entries[0].bill_type == "recharge"
        assert entries[0].amount == 5000
        assert db.scalar(select(NotificationJob.id).where(NotificationJob.payment_id == payment.id)) is None

        confirm_payment(db, payment, amount=payment.amount, currency="CNY")
        db.commit()
        assert wallet_balance(db, data["merchant_id"]) == 5000
        assert len(list(db.scalars(select(WalletLedger)))) == 1
    finally:
        db.close()


def test_recharge_cannot_refund(data):
    db = SessionLocal()
    try:
        _enable_recharge(db, data)
        payment = _new_recharge(db, data, amount=5000, request_no="norefund")
        confirm_payment(db, payment, amount=payment.amount, currency="CNY")
        db.commit()
        db.refresh(payment)
        with pytest.raises(AppError) as exc:
            create_refund(db, payment, amount=100, reason="test")
        assert exc.value.code == "RECHARGE_NOT_REFUNDABLE"
    finally:
        db.close()


def test_recharge_supplement_credits_once_without_notification(data):
    db = SessionLocal()
    try:
        _enable_recharge(db, data)
        payment = _new_recharge(db, data, amount=5000, request_no="supplement")
        payment = supplement_payment(
            db,
            payment,
            reason="已核实到账",
            evidence_no="BANK-1",
            operator_user_id=data["owner_id"],
            operator_email=data["merchant_email"],
            operator_display_name="测试商户",
        )[0]
        assert payment.status == "succeeded"
        assert wallet_balance(db, data["merchant_id"]) == 5000
        assert db.scalar(select(NotificationJob.id).where(NotificationJob.payment_id == payment.id)) is None
        with pytest.raises(AppError) as exc:
            supplement_payment(
                db,
                payment,
                reason="重复补单",
                operator_user_id=data["owner_id"],
                operator_email=data["merchant_email"],
                operator_display_name="测试商户",
            )
        assert exc.value.code == "PAYMENT_ALREADY_PAID"
        assert wallet_balance(db, data["merchant_id"]) == 5000
        from app.models import ManualCompletion
        outcomes = list(
            db.scalars(
                select(ManualCompletion.outcome)
                .where(ManualCompletion.payment_id == payment.id)
                .order_by(ManualCompletion.id)
            )
        )
        assert outcomes == ["succeeded", "already_succeeded"]
    finally:
        db.close()


def test_recharge_amount_rules():
    settings = RechargeSettings(
        id=1,
        enabled=True,
        preset_amounts="[5000,10000]",
        custom_amount_enabled=False,
        min_amount=100,
        max_amount=20000,
    )
    assert validate_amount(settings, 5000) == 5000
    with pytest.raises(AppError):
        validate_amount(settings, 6000)
    settings.custom_amount_enabled = True
    assert validate_amount(settings, 6000) == 6000
    with pytest.raises(AppError):
        validate_amount(settings, 30000)
    with pytest.raises(AppError):
        validate_amount(settings, 5050)


def test_recharge_availability_errors(data):
    db = SessionLocal()
    try:
        assert availability(db, None)[0] is False
        settings = _enable_recharge(db, data, enabled=False)
        assert availability(db, settings)[0] is False
        settings.enabled = True
        merchant = db.get(Merchant, settings.collector_merchant_id)
        merchant.status = "suspended"
        db.commit()
        assert availability(db, settings)[0] is False
    finally:
        db.close()


def test_initial_gift_once():
    db = SessionLocal()
    try:
        owner = User(
            email="gift-owner@test.local",
            password_hash=hash_password("Merchant@123456"),
            display_name="赠金商户",
            status="active",
        )
        db.add(owner)
        db.flush()
        merchant = create_merchant(db, name="赠金测试商户", owner_user_id=owner.id)
        assert merchant.initial_gift_state == "pending"
        first = grant_initial_gift(db, merchant)
        assert first is not None
        assert merchant.initial_gift_state == "granted"
        assert wallet_balance(db, merchant.id) == 1000
        second = grant_initial_gift(db, merchant)
        assert second is None
        assert wallet_balance(db, merchant.id) == 1000
    finally:
        db.close()


def test_admin_credit_is_idempotent(data):
    db = SessionLocal()
    try:
        first = credit_admin(
            db,
            merchant_id=data["merchant_id"],
            amount=500,
            bill_type=BILL_ADMIN_RECHARGE,
            idempotency_key="admin_recharge:1:req",
            evidence_no="BANK-9",
            operator_admin_id=1,
            operator_name="平台管理员",
            reason="线下转账",
        )
        second = credit_admin(
            db,
            merchant_id=data["merchant_id"],
            amount=500,
            bill_type=BILL_ADMIN_RECHARGE,
            idempotency_key="admin_recharge:1:req",
            evidence_no="BANK-9",
            operator_admin_id=1,
            operator_name="平台管理员",
            reason="线下转账",
        )
        db.commit()
        assert first.id == second.id
        assert wallet_balance(db, data["merchant_id"]) == 500
        assert len(list(db.scalars(select(WalletLedger)))) == 1
        wallet = db.scalar(select(MerchantWallet).where(MerchantWallet.merchant_id == data["merchant_id"]))
        assert wallet is not None and wallet.balance == 500
    finally:
        db.close()


def test_management_wallet_api_validates_amount_and_targets_current_merchant(
    management, data, monkeypatch
):
    from app.management import console as console_api
    from conftest import login

    db = SessionLocal()
    try:
        _enable_recharge(db, data, preset_amounts="[5000]", custom_amount_enabled=False)
    finally:
        db.close()
    me = login(management, data["merchant_email"], data["merchant_password"])
    headers = {"X-CSRF-Token": me["csrf_token"]}
    overview = management.get("/api/console/wallet")
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["balance"] == 0
    assert body["recharge"]["available"] is True
    assert body["recharge"]["preset_amounts"] == [5000]

    captured = {}

    def fake_gateway(method, path, payload=None, **kwargs):
        captured["method"] = method
        captured["path"] = path
        captured["payload"] = payload
        return {"data": {"payment": {"payment_id": "pay_x"}, "pay_url": "http://pay/x"}}

    monkeypatch.setattr(console_api, "gateway_request", fake_gateway)
    invalid = management.post(
        "/api/console/wallet/recharges",
        json={"amount": 6000, "channel_type": 1, "request_no": "bad"},
        headers=headers,
    )
    assert invalid.status_code == 400
    assert not captured

    created = management.post(
        "/api/console/wallet/recharges",
        json={"amount": 5000, "channel_type": 1, "request_no": "ok"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    assert captured["path"] == "/internal/v1/recharges"
    assert captured["payload"]["beneficiary_merchant_id"] == data["merchant_id"]
    assert captured["payload"]["collector_app_id"] != data["app_id"]
    assert captured["payload"]["amount"] == 5000
    assert created.json()["pay_url"] == "http://pay/x"


def test_personal_qr_recharge_credits_actual_paid_amount(data):
    from conftest import enable_personal_qr

    db = SessionLocal()
    try:
        settings = _enable_recharge(db, data)
        collector_merchant_id = settings.collector_merchant_id
        collector_app_id = settings.collector_app_id
    finally:
        db.close()
    enable_personal_qr(
        {"merchant_id": collector_merchant_id, "app_id": collector_app_id},
        content="wxp://weimapay-recharge-test",
        name="充值收款码",
    )
    db = SessionLocal()
    try:
        first = _new_recharge(db, data, amount=5000, request_no="qr-1")
        second = _new_recharge(db, data, amount=5000, request_no="qr-2")
        assert first.amount == 5000
        assert second.amount == 5001
        confirm_payment(db, second, amount=second.amount, currency="CNY")
        db.commit()
        assert wallet_balance(db, data["merchant_id"]) == 5001
        entry = db.scalar(
            select(WalletLedger).where(WalletLedger.payment_id == second.id)
        )
        assert entry is not None and entry.amount == 5001
    finally:
        db.close()


def test_recharge_availability_all_failure_reasons(data):
    db = SessionLocal()
    try:
        assert availability(db, None) == (False, "充值功能未配置")
        settings = _enable_recharge(db, data, enabled=False)
        assert availability(db, settings) == (False, "充值功能暂未开放")
        settings.enabled = True
        settings.collector_merchant_id = None
        assert availability(db, settings) == (False, "充值收款商户未设置")
        settings.collector_merchant_id = 999999
        assert availability(db, settings) == (False, "充值收款商户不存在")

        merchant = db.get(Merchant, data["merchant_id"])
        assert merchant is not None
        merchant.status = "suspended"
        settings.collector_merchant_id = merchant.id
        assert availability(db, settings) == (False, "充值收款商户不可用")
        merchant.status = "active"

        settings.collector_app_id = None
        assert availability(db, settings) == (False, "充值收款应用未设置")
        settings.collector_app_id = 999999
        assert availability(db, settings) == (False, "充值收款应用不存在")

        app = db.get(MerchantApp, data["app_id"])
        assert app is not None
        app.status = "disabled"
        settings.collector_app_id = app.id
        assert availability(db, settings) == (False, "充值收款应用不可用")
        app.status = "active"

        owner = db.get(User, data["owner_id"])
        assert owner is not None
        other = create_merchant(db, name="其他收款商户", owner_user_id=owner.id, commission_rate_bps=0)
        other.status = "active"
        other_app, _ = create_app(db, other.id, {"name": "其他应用", "allowed_channels": ["wechat_qr"]})
        settings.collector_app_id = other_app.id
        assert availability(db, settings) == (False, "充值收款应用不存在")

        settings.collector_app_id = app.id
        publication = db.get(AppPublication, app.id)
        assert publication is not None
        db.delete(publication)
        db.flush()
        assert availability(db, settings) == (False, "充值收款应用未配置收款方式")
    finally:
        db.close()


def test_management_recharge_api_reports_unavailable(management, data):
    from conftest import login

    db = SessionLocal()
    try:
        _enable_recharge(db, data, enabled=False)
    finally:
        db.close()
    me = login(management, data["merchant_email"], data["merchant_password"])
    response = management.post(
        "/api/console/wallet/recharges",
        json={"amount": 5000, "channel_type": 1, "request_no": "disabled"},
        headers={"X-CSRF-Token": me["csrf_token"]},
    )
    assert response.status_code == 409
    assert "充值功能暂未开放" in response.text


def test_collector_merchant_cannot_recharge(management, data):
    from conftest import login

    db = SessionLocal()
    try:
        settings = _enable_recharge(
            db,
            data,
            collector_merchant_id=data["merchant_id"],
            collector_app_id=data["app_id"],
        )
        available, reason = availability(
            db, settings, target_merchant_id=data["merchant_id"]
        )
        assert available is False and reason == "平台充值收款商户不能充值"
        publication = db.get(AppPublication, data["app_id"])
        with pytest.raises(AppError) as exc:
            create_recharge_order(
                db,
                publication,
                beneficiary_merchant_id=data["merchant_id"],
                amount=5000,
                channel_type=1,
                request_no="self-recharge",
            )
        assert exc.value.code == "RECHARGE_SELF_NOT_ALLOWED"
    finally:
        db.close()
    me = login(management, data["merchant_email"], data["merchant_password"])
    response = management.post(
        "/api/console/wallet/recharges",
        json={"amount": 5000, "channel_type": 1, "request_no": "self-recharge"},
        headers={"X-CSRF-Token": me["csrf_token"]},
    )
    assert response.status_code == 409
    assert "平台充值收款商户不能充值" in response.text
