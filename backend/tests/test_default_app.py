from __future__ import annotations

from sqlalchemy import func, select

from app.cli import backfill_default_apps
from app.core.crypto import decrypt_secret
from app.core.db import SessionLocal
from app.models import (
    AppPublication,
    AuditLog,
    Merchant,
    MerchantApp,
    User,
)
from app.services.auth import hash_password
from app.services import control
from app.services.control import create_app, create_merchant, ensure_first_app


def _pending_merchant(db, email: str, name: str) -> Merchant:
    user = User(
        email=email,
        password_hash=hash_password("Owner@123456"),
        display_name=name,
        status="active",
    )
    db.add(user)
    db.flush()
    merchant, _ = create_merchant(db, name=name, owner_user_id=user.id)
    db.commit()
    return merchant


def test_first_app_is_created_once_with_normal_defaults(data):
    db = SessionLocal()
    try:
        merchant = _pending_merchant(
            db, "default-app@test.local", "默认应用测试商户"
        )
        merchant_id = merchant.id
        app, created = ensure_first_app(db, merchant_id)
        db.commit()
        assert created is True
        assert app is not None
        assert app.name == "默认收款应用"
        assert app.status == "active"
        assert app.fee_bps == 38
        assert app.legacy_timeout_minutes == 5
        assert app.legacy_mid and app.legacy_mid.isdigit()
        assert set(app.allowed_channels.split(",")) == {"wechat_qr", "alipay_qr"}
        assert decrypt_secret(app.legacy_key_enc)
        assert decrypt_secret(app.v2_secret_enc)
        assert app.v2_key_id
        assert db.get(AppPublication, app.id) is not None

        same, again = ensure_first_app(db, merchant_id)
        db.commit()
        assert same is None
        assert again is False
        assert (
            db.scalar(
                select(func.count(MerchantApp.id)).where(
                    MerchantApp.merchant_id == merchant_id
                )
            )
            == 1
        )

        # Renaming or disabling an existing app must not recreate the default.
        app.name = "商户改过的应用名"
        app.status = "disabled"
        db.commit()
        assert ensure_first_app(db, merchant_id) == (None, False)
        db.commit()
        assert (
            db.scalar(
                select(func.count(MerchantApp.id)).where(
                    MerchantApp.merchant_id == merchant_id
                )
            )
            == 1
        )

        # An app created before approval also suppresses the automatic default.
        second = _pending_merchant(db, "existing-app@test.local", "已有应用商户")
        create_app(
            db,
            second.id,
            {"name": "商户自行创建的应用", "allowed_channels": ["wechat_qr"]},
        )
        db.commit()
        assert ensure_first_app(db, second.id) == (None, False)
        db.commit()
        assert (
            db.scalar(
                select(func.count(MerchantApp.id)).where(
                    MerchantApp.merchant_id == second.id
                )
            )
            == 1
        )
    finally:
        db.close()


def test_first_app_can_be_created_before_any_channel_is_enabled():
    db = SessionLocal()
    try:
        merchant = _pending_merchant(
            db, "no-channel@test.local", "暂无渠道测试商户"
        )
        app, created = ensure_first_app(db, merchant.id)
        db.commit()
        assert created is True
        assert app is not None
        assert app.name == "默认收款应用"
        assert app.allowed_channels == ""
        assert db.get(AppPublication, app.id) is not None
    finally:
        db.close()


def test_failed_default_creation_rolls_back_approval_state(data, monkeypatch):
    db = SessionLocal()
    try:
        merchant = _pending_merchant(
            db, "rollback-app@test.local", "回滚测试商户"
        )
        merchant.status = "active"
        db.flush()

        def fail(*_args, **_kwargs):
            raise RuntimeError("forced default app failure")

        monkeypatch.setattr(control, "create_app", fail)
        try:
            ensure_first_app(db, merchant.id)
        except RuntimeError:
            db.rollback()
        merchant_id = merchant.id
    finally:
        db.close()

    with SessionLocal() as check:
        merchant = check.get(Merchant, merchant_id)
        assert merchant is not None
        assert merchant.status == "pending"
        assert (
            check.scalar(
                select(func.count(MerchantApp.id)).where(
                    MerchantApp.merchant_id == merchant_id
                )
            )
            == 0
        )


def test_backfill_default_apps_is_previewable_and_idempotent(data, capsys):
    db = SessionLocal()
    try:
        merchant = _pending_merchant(
            db, "backfill-app@test.local", "历史补建商户"
        )
        merchant.status = "active"
        db.commit()
        merchant_id = merchant.id
    finally:
        db.close()

    backfill_default_apps(apply=False)
    preview = capsys.readouterr().out
    assert "历史补建商户" in preview
    assert "未修改数据" in preview
    with SessionLocal() as check:
        assert (
            check.scalar(
                select(func.count(MerchantApp.id)).where(
                    MerchantApp.merchant_id == merchant_id
                )
            )
            == 0
        )

    backfill_default_apps(apply=True)
    assert "本次创建默认应用：1" in capsys.readouterr().out
    backfill_default_apps(apply=True)
    assert "本次创建默认应用：0" in capsys.readouterr().out
    with SessionLocal() as check:
        apps = list(
            check.scalars(
                select(MerchantApp).where(MerchantApp.merchant_id == merchant_id)
            )
        )
        assert [app.name for app in apps] == ["默认收款应用"]
        audit = check.scalar(
            select(AuditLog).where(
                AuditLog.merchant_id == merchant_id,
                AuditLog.action == "app.create",
            )
        )
        assert audit is not None
        assert audit.actor_type == "system"
        assert audit.app_id == apps[0].id
